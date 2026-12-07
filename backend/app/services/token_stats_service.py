"""Read-only analytics service for ChipAgent user token usage and session history."""

from __future__ import annotations

import csv
import io
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.user import User

SESSIONS_DIR = Path(os.environ.get("CHIPAGENT_SESSIONS_DIR", "/app/chipagent_sessions"))
DATA_DIR = Path(os.environ.get("CHIPAGENT_DATA_DIR", "/app/chipagent_data"))

GRANULARITIES = ("hour", "day", "week", "month")

_OWNER_DIR_RE = re.compile(r"^--app-workspace-users-(.+)--$")
_USER_ID_RE = re.compile(r"^u(\d+)(?:_|$)")
_INJECTED_PREFIXES = (
    "Current runtime context.",
    "<system-reminder>",
    "Time sampled while preparing",
)


@dataclass
class TokenStepRecord:
    """Single assistant invocation step with token accounting across all providers and models."""

    session_id: str
    user_key: str
    username: str
    provider: str
    model: str
    turn: int
    step: int
    timestamp: datetime
    input_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    output_tokens: int
    total_tokens: int

    @property
    def total_input(self) -> int:
        return self.input_tokens + self.cache_read_tokens + self.cache_write_tokens

    @property
    def non_cache_total(self) -> int:
        return self.input_tokens + self.cache_write_tokens + self.output_tokens

    @property
    def grand_total(self) -> int:
        computed = self.input_tokens + self.cache_read_tokens + self.cache_write_tokens + self.output_tokens
        return max(self.total_tokens, computed)


@dataclass
class SessionSummaryRecord:
    """Aggregated metadata and token totals for a single ChipAgent session."""

    session_id: str
    user_key: str
    user_id: Optional[int]
    username: str
    email: str
    role: str
    title: str
    cwd: str
    created_at: Optional[datetime]
    last_active_at: Optional[datetime]
    jsonl_path: Path
    step_count: int = 0
    turn_count: int = 0
    input_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    providers: set[str] = field(default_factory=set)
    models: set[str] = field(default_factory=set)

    @property
    def total_input(self) -> int:
        return self.input_tokens + self.cache_read_tokens + self.cache_write_tokens

    @property
    def non_cache_total(self) -> int:
        return self.input_tokens + self.cache_write_tokens + self.output_tokens

    @property
    def grand_total(self) -> int:
        computed = self.input_tokens + self.cache_read_tokens + self.cache_write_tokens + self.output_tokens
        return max(self.total_tokens, computed)

    @property
    def cache_hit_rate(self) -> float:
        denom = self.total_input
        return round((self.cache_read_tokens / denom) * 100.0, 2) if denom > 0 else 0.0


def _safe_int(value: Any) -> int:
    if value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _ms_to_dt(ms: Any, tz: timezone) -> Optional[datetime]:
    if ms is None:
        return None
    try:
        val = float(ms)
        if val <= 0:
            return None
        # Handle millisecond epoch timestamps
        if val > 1e11:
            val /= 1000.0
        return datetime.fromtimestamp(val, tz=tz)
    except (TypeError, ValueError, OSError):
        return None


def _load_session_owners() -> dict[str, str]:
    owners_path = DATA_DIR / "session_owners.json"
    if not owners_path.is_file():
        return {}
    try:
        data = json.loads(owners_path.read_text(encoding="utf-8", errors="replace"))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
    except Exception as exc:
        print(f"[token_stats] Failed to read session_owners.json: {exc}")
    return {}


def _load_db_users(db: Session) -> dict[int, dict[str, Any]]:
    users_map: dict[int, dict[str, Any]] = {}
    try:
        for u in db.query(User).all():
            users_map[u.id] = {
                "id": u.id,
                "username": u.username or f"user_{u.id}",
                "email": u.email or "",
                "role": u.role or "user",
            }
    except Exception as exc:
        print(f"[token_stats] Failed to load users from DB: {exc}")
    return users_map


def _resolve_owner_identity(owner_key: str, db_users: dict[int, dict[str, Any]]) -> tuple[Optional[int], str, str, str]:
    if not owner_key:
        return None, "unknown", "", ""
    m = _USER_ID_RE.match(owner_key)
    if m:
        uid = int(m.group(1))
        if uid in db_users:
            info = db_users[uid]
            return uid, info["username"], info["email"], info["role"]
        parts = owner_key.split("_")[1:]
        if len(parts) >= 2 and re.fullmatch(r"[0-9a-f]{6}", parts[-1]):
            parts = parts[:-1]
        return uid, "_".join(parts) or owner_key, "", ""
    return None, owner_key, "", ""


def _extract_text_blocks(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    texts: list[str] = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text":
            t = str(block.get("text") or "").strip()
            if t:
                texts.append(t)
    return "\n".join(texts).strip()


def _is_real_user_message(data: dict[str, Any], text: str) -> bool:
    if not text:
        return False
    source = data.get("source")
    if isinstance(source, dict) and source.get("kind") not in (None, "", "user", "human"):
        return False
    for prefix in _INJECTED_PREFIXES:
        if text.startswith(prefix):
            return False
    return True


def _clean_title(raw: str, fallback: str) -> str:
    text = re.sub(r"\s+", " ", (raw or "")).strip()
    if not text:
        return fallback
    return text[:90] + ("..." if len(text) > 90 else "")


def scan_all_sessions(
    db: Session,
    tz_offset_minutes: int = 480,
) -> tuple[list[TokenStepRecord], dict[str, SessionSummaryRecord], int]:
    """Scan all ChipAgent session.v3.jsonl files across every user, provider, and model."""
    tz = timezone(timedelta(minutes=tz_offset_minutes))
    owners_map = _load_session_owners()
    db_users = _load_db_users(db)

    steps: list[TokenStepRecord] = []
    sessions: dict[str, SessionSummaryRecord] = {}
    scanned_files = 0

    if not SESSIONS_DIR.is_dir():
        return steps, sessions, scanned_files

    for workspace_dir in sorted(SESSIONS_DIR.iterdir()):
        if not workspace_dir.is_dir():
            continue
        dir_match = _OWNER_DIR_RE.match(workspace_dir.name)
        dir_owner_key = dir_match.group(1) if dir_match else workspace_dir.name

        for sess_dir in sorted(workspace_dir.iterdir()):
            if not sess_dir.is_dir():
                continue
            jsonl_path = sess_dir / "session.v3.jsonl"
            if not jsonl_path.is_file():
                continue

            scanned_files += 1
            session_id = sess_dir.name
            owner_key = owners_map.get(session_id) or dir_owner_key
            uid, username, email, role = _resolve_owner_identity(owner_key, db_users)

            created_at: Optional[datetime] = None
            last_active_at: Optional[datetime] = None
            cwd = ""
            explicit_title = ""
            first_user_text = ""
            current_provider = ""
            current_model = ""
            turns_seen: set[int] = set()
            session_steps: list[TokenStepRecord] = []

            try:
                with jsonl_path.open("r", encoding="utf-8", errors="replace") as fh:
                    for raw_line in fh:
                        raw_line = raw_line.strip()
                        if not raw_line:
                            continue
                        try:
                            ev = json.loads(raw_line)
                        except json.JSONDecodeError:
                            continue

                        ev_type = ev.get("type")
                        ev_time = _ms_to_dt(ev.get("time"), tz)
                        if ev_time and (last_active_at is None or ev_time > last_active_at):
                            last_active_at = ev_time

                        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}

                        if ev_type == "session":
                            created_dt = _ms_to_dt(ev.get("createdAt"), tz)
                            if created_dt:
                                created_at = created_dt
                                if last_active_at is None or created_dt > last_active_at:
                                    last_active_at = created_dt
                            cwd = str(ev.get("cwd") or "")
                        elif ev_type == "session/title":
                            t_val = data.get("title") or ev.get("title")
                            if isinstance(t_val, str) and t_val.strip():
                                explicit_title = t_val.strip()
                        elif ev_type == "model/selection":
                            if data.get("provider"):
                                current_provider = str(data["provider"])
                            if data.get("model"):
                                current_model = str(data["model"])
                        elif ev_type == "request/context":
                            if data.get("provider"):
                                current_provider = str(data["provider"])
                            if data.get("model"):
                                current_model = str(data["model"])
                        elif ev_type == "request/header":
                            cfg = (data.get("header") or {}).get("config") or {}
                            if cfg.get("provider"):
                                current_provider = str(cfg["provider"])
                            if cfg.get("model"):
                                current_model = str(cfg["model"])
                        elif ev_type == "user/message":
                            txt = _extract_text_blocks(data.get("content"))
                            if _is_real_user_message(data, txt) and not first_user_text:
                                first_user_text = txt
                        elif ev_type == "assistant/message":
                            usage = data.get("usage")
                            if not isinstance(usage, dict):
                                continue
                            msg = data.get("message") if isinstance(data.get("message"), dict) else {}
                            src = msg.get("source") if isinstance(msg.get("source"), dict) else {}
                            provider = str(src.get("provider") or current_provider or "unknown")
                            model = str(src.get("model") or current_model or "unknown")
                            turn_no = _safe_int(data.get("turn"))
                            step_no = _safe_int(data.get("step"))
                            if turn_no > 0:
                                turns_seen.add(turn_no)

                            in_tok = _safe_int(usage.get("inputTokens"))
                            cr_tok = _safe_int(usage.get("cacheReadTokens"))
                            cw_tok = _safe_int(usage.get("cacheWriteTokens"))
                            out_tok = _safe_int(usage.get("outputTokens"))
                            tot_tok = _safe_int(usage.get("totalTokens"))

                            ts = ev_time or created_at or datetime.fromtimestamp(jsonl_path.stat().st_mtime, tz=tz)
                            rec = TokenStepRecord(
                                session_id=session_id,
                                user_key=owner_key,
                                username=username,
                                provider=provider,
                                model=model,
                                turn=turn_no,
                                step=step_no,
                                timestamp=ts,
                                input_tokens=in_tok,
                                cache_read_tokens=cr_tok,
                                cache_write_tokens=cw_tok,
                                output_tokens=out_tok,
                                total_tokens=tot_tok,
                            )
                            session_steps.append(rec)
            except OSError as exc:
                print(f"[token_stats] Failed reading {jsonl_path}: {exc}")
                continue

            if created_at is None:
                created_at = datetime.fromtimestamp(jsonl_path.stat().st_mtime, tz=tz)
            if last_active_at is None:
                last_active_at = created_at

            summary = SessionSummaryRecord(
                session_id=session_id,
                user_key=owner_key,
                user_id=uid,
                username=username,
                email=email,
                role=role,
                title=_clean_title(explicit_title or first_user_text, session_id),
                cwd=cwd,
                created_at=created_at,
                last_active_at=last_active_at,
                jsonl_path=jsonl_path,
                step_count=len(session_steps),
                turn_count=len(turns_seen),
            )
            for s in session_steps:
                summary.input_tokens += s.input_tokens
                summary.cache_read_tokens += s.cache_read_tokens
                summary.cache_write_tokens += s.cache_write_tokens
                summary.output_tokens += s.output_tokens
                summary.total_tokens += s.grand_total
                summary.providers.add(s.provider)
                summary.models.add(s.model)
                steps.append(s)

            sessions[session_id] = summary

    return steps, sessions, scanned_files


def _bucket_key_and_label(dt: datetime, granularity: str) -> tuple[str, str]:
    if granularity == "hour":
        key = dt.strftime("%Y-%m-%d %H:00")
        return key, key
    if granularity == "week":
        monday = dt - timedelta(days=dt.weekday())
        sunday = monday + timedelta(days=6)
        iso = dt.isocalendar()
        key = f"{iso.year}-W{iso.week:02d}"
        label = f"{key} ({monday.strftime('%m-%d')}~{sunday.strftime('%m-%d')})"
        return key, label
    if granularity == "month":
        key = dt.strftime("%Y-%m")
        return key, key
    key = dt.strftime("%Y-%m-%d")
    return key, key


def _build_continuous_chart_buckets(
    buckets_map: dict[str, dict[str, Any]],
    granularity: str,
    recent_days: Optional[int],
    now: datetime,
) -> list[dict[str, Any]]:
    """Fill missing hour/day slots for fixed ranges (24h/7d/30d) so bar charts stay continuous."""
    def _empty_slot(key: str, label: str) -> dict[str, Any]:
        return {
            "bucket_key": key,
            "bucket_label": label,
            "conversations": 0,
            "steps": 0,
            "input_tokens": 0,
            "cache_read_tokens": 0,
            "cache_write_tokens": 0,
            "output_tokens": 0,
            "non_cache_total": 0,
            "grand_total": 0,
            "cache_hit_rate": 0.0,
        }

    if granularity == "hour" and recent_days == 1:
        end_hr = now.replace(minute=0, second=0, microsecond=0)
        start_hr = end_hr - timedelta(hours=23)
        slots: list[dict[str, Any]] = []
        cur = start_hr
        while cur <= end_hr:
            k, lbl = _bucket_key_and_label(cur, "hour")
            slots.append(buckets_map.get(k, _empty_slot(k, lbl)))
            cur += timedelta(hours=1)
        return slots

    if granularity == "day" and recent_days in (7, 30):
        end_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        start_day = end_day - timedelta(days=recent_days - 1)
        slots = []
        cur = start_day
        while cur <= end_day:
            k, lbl = _bucket_key_and_label(cur, "day")
            slots.append(buckets_map.get(k, _empty_slot(k, lbl)))
            cur += timedelta(days=1)
        return slots

    return [buckets_map[k] for k in sorted(buckets_map.keys())]


def build_overview_payload(
    db: Session,
    granularity: str = "day",
    recent_days: Optional[int] = None,
    user_key: Optional[str] = None,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    tz_offset_minutes: int = 480,
) -> dict[str, Any]:
    """Build complete multi-user, multi-model token analytics payload."""
    if granularity not in GRANULARITIES:
        granularity = "day"

    tz = timezone(timedelta(minutes=tz_offset_minutes))
    now = datetime.now(tz)
    cutoff = (now - timedelta(days=recent_days)) if recent_days and recent_days > 0 else None

    all_steps, all_sessions, scanned_files = scan_all_sessions(db, tz_offset_minutes)

    user_options_map: dict[str, dict[str, Any]] = {}
    all_providers: set[str] = set()
    all_models: set[str] = set()
    for sess in all_sessions.values():
        if sess.user_key not in user_options_map:
            user_options_map[sess.user_key] = {
                "user_key": sess.user_key,
                "user_id": sess.user_id,
                "username": sess.username,
                "email": sess.email,
                "role": sess.role,
            }
        all_providers.update(sess.providers)
        all_models.update(sess.models)

    filtered_steps: list[TokenStepRecord] = []
    for s in all_steps:
        if cutoff and s.timestamp < cutoff:
            continue
        if user_key and user_key != "all" and s.user_key != user_key:
            continue
        if provider and provider != "all" and s.provider != provider:
            continue
        if model and model != "all" and s.model != model:
            continue
        filtered_steps.append(s)

    total_input = 0
    total_cache_read = 0
    total_cache_write = 0
    total_output = 0
    total_grand = 0
    active_sessions: set[str] = set()
    active_users: set[str] = set()
    active_models: set[str] = set()

    bucket_acc: dict[str, dict[str, Any]] = {}
    user_acc: dict[str, dict[str, Any]] = {}
    model_acc: dict[tuple[str, str], dict[str, Any]] = {}

    for s in filtered_steps:
        active_sessions.add(s.session_id)
        active_users.add(s.user_key)
        active_models.add(f"{s.provider}/{s.model}")

        total_input += s.input_tokens
        total_cache_read += s.cache_read_tokens
        total_cache_write += s.cache_write_tokens
        total_output += s.output_tokens
        total_grand += s.grand_total

        b_key, b_label = _bucket_key_and_label(s.timestamp, granularity)
        b_entry = bucket_acc.get(b_key)
        if b_entry is None:
            b_entry = {
                "bucket_key": b_key,
                "bucket_label": b_label,
                "sessions": set(),
                "steps": 0,
                "input_tokens": 0,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "output_tokens": 0,
                "grand_total": 0,
                "conv_map": {},
            }
            bucket_acc[b_key] = b_entry

        b_entry["sessions"].add(s.session_id)
        b_entry["steps"] += 1
        b_entry["input_tokens"] += s.input_tokens
        b_entry["cache_read_tokens"] += s.cache_read_tokens
        b_entry["cache_write_tokens"] += s.cache_write_tokens
        b_entry["output_tokens"] += s.output_tokens
        b_entry["grand_total"] += s.grand_total

        cb = b_entry["conv_map"].get(s.session_id)
        if cb is None:
            sess_meta = all_sessions.get(s.session_id)
            cb = {
                "session_id": s.session_id,
                "title": sess_meta.title if sess_meta else s.session_id,
                "user_key": s.user_key,
                "username": s.username,
                "models": set(),
                "providers": set(),
                "steps": 0,
                "input_tokens": 0,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "output_tokens": 0,
                "grand_total": 0,
            }
            b_entry["conv_map"][s.session_id] = cb
        cb["models"].add(s.model)
        cb["providers"].add(s.provider)
        cb["steps"] += 1
        cb["input_tokens"] += s.input_tokens
        cb["cache_read_tokens"] += s.cache_read_tokens
        cb["cache_write_tokens"] += s.cache_write_tokens
        cb["output_tokens"] += s.output_tokens
        cb["grand_total"] += s.grand_total

        u_entry = user_acc.get(s.user_key)
        if u_entry is None:
            sess_meta = all_sessions.get(s.session_id)
            u_entry = {
                "user_key": s.user_key,
                "user_id": sess_meta.user_id if sess_meta else None,
                "username": s.username,
                "email": sess_meta.email if sess_meta else "",
                "role": sess_meta.role if sess_meta else "",
                "sessions": set(),
                "models": set(),
                "providers": set(),
                "steps": 0,
                "input_tokens": 0,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "output_tokens": 0,
                "grand_total": 0,
                "last_active_at": s.timestamp,
            }
            user_acc[s.user_key] = u_entry
        u_entry["sessions"].add(s.session_id)
        u_entry["models"].add(s.model)
        u_entry["providers"].add(s.provider)
        u_entry["steps"] += 1
        u_entry["input_tokens"] += s.input_tokens
        u_entry["cache_read_tokens"] += s.cache_read_tokens
        u_entry["cache_write_tokens"] += s.cache_write_tokens
        u_entry["output_tokens"] += s.output_tokens
        u_entry["grand_total"] += s.grand_total
        if s.timestamp > u_entry["last_active_at"]:
            u_entry["last_active_at"] = s.timestamp

        mk = (s.provider, s.model)
        m_entry = model_acc.get(mk)
        if m_entry is None:
            m_entry = {
                "provider": s.provider,
                "model": s.model,
                "users": set(),
                "sessions": set(),
                "steps": 0,
                "input_tokens": 0,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "output_tokens": 0,
                "grand_total": 0,
                "last_active_at": s.timestamp,
            }
            model_acc[mk] = m_entry
        m_entry["users"].add(s.user_key)
        m_entry["sessions"].add(s.session_id)
        m_entry["steps"] += 1
        m_entry["input_tokens"] += s.input_tokens
        m_entry["cache_read_tokens"] += s.cache_read_tokens
        m_entry["cache_write_tokens"] += s.cache_write_tokens
        m_entry["output_tokens"] += s.output_tokens
        m_entry["grand_total"] += s.grand_total
        if s.timestamp > m_entry["last_active_at"]:
            m_entry["last_active_at"] = s.timestamp

    buckets_by_key: dict[str, dict[str, Any]] = {}
    for b_key, b in bucket_acc.items():
        b_total_in = b["input_tokens"] + b["cache_read_tokens"] + b["cache_write_tokens"]
        b_non_cache = b["input_tokens"] + b["cache_write_tokens"] + b["output_tokens"]
        b_hit_rate = round((b["cache_read_tokens"] / b_total_in) * 100.0, 2) if b_total_in > 0 else 0.0

        conv_list = []
        for cb in b["conv_map"].values():
            cb_non_cache = cb["input_tokens"] + cb["cache_write_tokens"] + cb["output_tokens"]
            conv_list.append({
                "session_id": cb["session_id"],
                "title": cb["title"],
                "user_key": cb["user_key"],
                "username": cb["username"],
                "providers": sorted(cb["providers"]),
                "models": sorted(cb["models"]),
                "steps": cb["steps"],
                "input_tokens": cb["input_tokens"],
                "cache_read_tokens": cb["cache_read_tokens"],
                "cache_write_tokens": cb["cache_write_tokens"],
                "output_tokens": cb["output_tokens"],
                "non_cache_total": cb_non_cache,
                "grand_total": cb["grand_total"],
            })
        conv_list.sort(key=lambda x: x["non_cache_total"], reverse=True)

        buckets_by_key[b_key] = {
            "bucket_key": b["bucket_key"],
            "bucket_label": b["bucket_label"],
            "conversations": len(b["sessions"]),
            "steps": b["steps"],
            "input_tokens": b["input_tokens"],
            "cache_read_tokens": b["cache_read_tokens"],
            "cache_write_tokens": b["cache_write_tokens"],
            "output_tokens": b["output_tokens"],
            "non_cache_total": b_non_cache,
            "grand_total": b["grand_total"],
            "cache_hit_rate": b_hit_rate,
            "conversation_breakdown": conv_list,
        }

    buckets_desc = [buckets_by_key[k] for k in sorted(buckets_by_key.keys(), reverse=True)]
    chart_buckets = _build_continuous_chart_buckets(
        {
            k: {fk: fv for fk, fv in v.items() if fk != "conversation_breakdown"}
            for k, v in buckets_by_key.items()
        },
        granularity=granularity,
        recent_days=recent_days,
        now=now,
    )

    total_non_cache = total_input + total_cache_write + total_output
    total_in_all = total_input + total_cache_read + total_cache_write
    total_hit_rate = round((total_cache_read / total_in_all) * 100.0, 2) if total_in_all > 0 else 0.0

    user_breakdown = []
    for u in user_acc.values():
        u_in_all = u["input_tokens"] + u["cache_read_tokens"] + u["cache_write_tokens"]
        u_non_cache = u["input_tokens"] + u["cache_write_tokens"] + u["output_tokens"]
        user_breakdown.append({
            "user_key": u["user_key"],
            "user_id": u["user_id"],
            "username": u["username"],
            "email": u["email"],
            "role": u["role"],
            "conversations": len(u["sessions"]),
            "steps": u["steps"],
            "input_tokens": u["input_tokens"],
            "cache_read_tokens": u["cache_read_tokens"],
            "cache_write_tokens": u["cache_write_tokens"],
            "output_tokens": u["output_tokens"],
            "non_cache_total": u_non_cache,
            "grand_total": u["grand_total"],
            "cache_hit_rate": round((u["cache_read_tokens"] / u_in_all) * 100.0, 2) if u_in_all > 0 else 0.0,
            "share_pct": round((u_non_cache / total_non_cache) * 100.0, 2) if total_non_cache > 0 else 0.0,
            "providers": sorted(u["providers"]),
            "models": sorted(u["models"]),
            "last_active_at": u["last_active_at"].isoformat(),
        })
    user_breakdown.sort(key=lambda x: x["non_cache_total"], reverse=True)

    model_breakdown = []
    for m in model_acc.values():
        m_in_all = m["input_tokens"] + m["cache_read_tokens"] + m["cache_write_tokens"]
        m_non_cache = m["input_tokens"] + m["cache_write_tokens"] + m["output_tokens"]
        model_breakdown.append({
            "provider": m["provider"],
            "model": m["model"],
            "users": len(m["users"]),
            "conversations": len(m["sessions"]),
            "steps": m["steps"],
            "input_tokens": m["input_tokens"],
            "cache_read_tokens": m["cache_read_tokens"],
            "cache_write_tokens": m["cache_write_tokens"],
            "output_tokens": m["output_tokens"],
            "non_cache_total": m_non_cache,
            "grand_total": m["grand_total"],
            "cache_hit_rate": round((m["cache_read_tokens"] / m_in_all) * 100.0, 2) if m_in_all > 0 else 0.0,
            "share_pct": round((m_non_cache / total_non_cache) * 100.0, 2) if total_non_cache > 0 else 0.0,
            "last_active_at": m["last_active_at"].isoformat(),
        })
    model_breakdown.sort(key=lambda x: x["non_cache_total"], reverse=True)

    axis_mode = "auto"
    if granularity == "hour" and recent_days == 1:
        axis_mode = "24h"
    elif granularity == "day" and recent_days == 7:
        axis_mode = "7d"
    elif granularity == "day" and recent_days == 30:
        axis_mode = "30d"

    return {
        "scanned_files": scanned_files,
        "generated_at": now.isoformat(),
        "axis_mode": axis_mode,
        "summary": {
            "conversations": len(active_sessions),
            "total_sessions_scanned": len(all_sessions),
            "steps": len(filtered_steps),
            "active_users": len(active_users),
            "active_models": len(active_models),
            "input_tokens": total_input,
            "cache_read_tokens": total_cache_read,
            "cache_write_tokens": total_cache_write,
            "output_tokens": total_output,
            "non_cache_total": total_non_cache,
            "grand_total": total_grand,
            "cache_hit_rate": total_hit_rate,
        },
        "user_breakdown": user_breakdown,
        "model_breakdown": model_breakdown,
        "buckets": buckets_desc,
        "chart_buckets": chart_buckets,
        "filters": {
            "users": sorted(user_options_map.values(), key=lambda x: x["username"].lower()),
            "providers": sorted(all_providers),
            "models": sorted(all_models),
        },
    }


def list_conversations(
    db: Session,
    search: str = "",
    user_key: Optional[str] = None,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    only_with_tokens: bool = False,
    sort_by: str = "time_desc",
    tz_offset_minutes: int = 480,
) -> dict[str, Any]:
    """List historical ChipAgent sessions across all users and models."""
    _, all_sessions, scanned_files = scan_all_sessions(db, tz_offset_minutes)

    q = (search or "").strip().lower()
    items = []
    for sess in all_sessions.values():
        if user_key and user_key != "all" and sess.user_key != user_key:
            continue
        if provider and provider != "all" and provider not in sess.providers:
            continue
        if model and model != "all" and model not in sess.models:
            continue
        if only_with_tokens and sess.step_count <= 0:
            continue
        if q:
            haystack = " ".join([
                sess.title,
                sess.session_id,
                sess.username,
                sess.email,
                sess.user_key,
                " ".join(sess.models),
                " ".join(sess.providers),
            ]).lower()
            if q not in haystack:
                continue

        items.append({
            "session_id": sess.session_id,
            "title": sess.title,
            "user_key": sess.user_key,
            "user_id": sess.user_id,
            "username": sess.username,
            "email": sess.email,
            "role": sess.role,
            "cwd": sess.cwd,
            "created_at": sess.created_at.isoformat() if sess.created_at else None,
            "last_active_at": sess.last_active_at.isoformat() if sess.last_active_at else None,
            "step_count": sess.step_count,
            "turn_count": sess.turn_count,
            "input_tokens": sess.input_tokens,
            "cache_read_tokens": sess.cache_read_tokens,
            "cache_write_tokens": sess.cache_write_tokens,
            "output_tokens": sess.output_tokens,
            "non_cache_total": sess.non_cache_total,
            "grand_total": sess.grand_total,
            "cache_hit_rate": sess.cache_hit_rate,
            "providers": sorted(sess.providers),
            "models": sorted(sess.models),
        })

    if sort_by == "time_asc":
        items.sort(key=lambda x: x["last_active_at"] or "")
    elif sort_by == "tokens_desc":
        items.sort(key=lambda x: (x["non_cache_total"], x["last_active_at"] or ""), reverse=True)
    elif sort_by == "grand_desc":
        items.sort(key=lambda x: (x["grand_total"], x["last_active_at"] or ""), reverse=True)
    else:
        items.sort(key=lambda x: x["last_active_at"] or "", reverse=True)

    return {
        "scanned_files": scanned_files,
        "total": len(items),
        "items": items,
    }


def load_conversation_detail(
    db: Session,
    session_id: str,
    tz_offset_minutes: int = 480,
) -> Optional[dict[str, Any]]:
    """Load full chronological transcript (user requests, assistant replies, reasoning, tool calls, token usage)."""
    if not session_id or "/" in session_id or "\\" in session_id or ".." in session_id:
        return None

    tz = timezone(timedelta(minutes=tz_offset_minutes))
    _, all_sessions, _ = scan_all_sessions(db, tz_offset_minutes)
    sess = all_sessions.get(session_id)
    if sess is None or not sess.jsonl_path.is_file():
        return None

    events: list[dict[str, Any]] = []
    current_provider = ""
    current_model = ""
    tool_names_by_id: dict[str, str] = {}

    with sess.jsonl_path.open("r", encoding="utf-8", errors="replace") as fh:
        for raw_line in fh:
            raw_line = raw_line.strip()
            if not raw_line:
                continue
            try:
                ev = json.loads(raw_line)
            except json.JSONDecodeError:
                continue

            ev_type = ev.get("type")
            ev_time = _ms_to_dt(ev.get("time"), tz)
            ts_str = ev_time.isoformat() if ev_time else None
            data = ev.get("data") if isinstance(ev.get("data"), dict) else {}

            if ev_type == "model/selection":
                if data.get("provider"):
                    current_provider = str(data["provider"])
                if data.get("model"):
                    current_model = str(data["model"])
            elif ev_type == "request/context":
                if data.get("provider"):
                    current_provider = str(data["provider"])
                if data.get("model"):
                    current_model = str(data["model"])
            elif ev_type == "user/message":
                txt = _extract_text_blocks(data.get("content"))
                if not _is_real_user_message(data, txt):
                    continue
                events.append({
                    "seq": _safe_int(ev.get("seq")),
                    "role": "user",
                    "timestamp": ts_str,
                    "content": txt,
                    "thinking": "",
                    "tool_calls": [],
                    "provider": "",
                    "model": "",
                    "input_tokens": 0,
                    "cache_read_tokens": 0,
                    "cache_write_tokens": 0,
                    "output_tokens": 0,
                    "non_cache_total": 0,
                    "grand_total": 0,
                })
            elif ev_type == "assistant/message":
                msg = data.get("message") if isinstance(data.get("message"), dict) else {}
                blocks = msg.get("content") if isinstance(msg.get("content"), list) else []
                thinking_parts: list[str] = []
                text_parts: list[str] = []
                inline_tools: list[dict[str, Any]] = []
                for blk in blocks:
                    if not isinstance(blk, dict):
                        continue
                    btype = blk.get("type")
                    if btype in ("reasoning", "thinking"):
                        t = str(blk.get("text") or "").strip()
                        if t:
                            thinking_parts.append(t)
                    elif btype == "text":
                        t = str(blk.get("text") or "").strip()
                        if t:
                            text_parts.append(t)
                    elif btype in ("tool-call", "tool_call"):
                        tname = str(blk.get("name") or blk.get("toolName") or "tool")
                        tid = str(blk.get("id") or blk.get("callId") or "")
                        if tid:
                            tool_names_by_id[tid] = tname
                        inline_tools.append({
                            "id": tid,
                            "name": tname,
                            "args": blk.get("input") or blk.get("arguments") or blk.get("args"),
                        })

                src = msg.get("source") if isinstance(msg.get("source"), dict) else {}
                provider = str(src.get("provider") or current_provider or "unknown")
                model = str(src.get("model") or current_model or "unknown")
                usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
                in_tok = _safe_int(usage.get("inputTokens"))
                cr_tok = _safe_int(usage.get("cacheReadTokens"))
                cw_tok = _safe_int(usage.get("cacheWriteTokens"))
                out_tok = _safe_int(usage.get("outputTokens"))
                tot_tok = max(_safe_int(usage.get("totalTokens")), in_tok + cr_tok + cw_tok + out_tok)

                events.append({
                    "seq": _safe_int(ev.get("seq")),
                    "role": "assistant",
                    "turn": _safe_int(data.get("turn")),
                    "step": _safe_int(data.get("step")),
                    "timestamp": ts_str,
                    "content": "\n\n".join(text_parts).strip(),
                    "thinking": "\n\n".join(thinking_parts).strip(),
                    "tool_calls": inline_tools,
                    "provider": provider,
                    "model": model,
                    "input_tokens": in_tok,
                    "cache_read_tokens": cr_tok,
                    "cache_write_tokens": cw_tok,
                    "output_tokens": out_tok,
                    "non_cache_total": in_tok + cw_tok + out_tok,
                    "grand_total": tot_tok,
                })
            elif ev_type == "tool/call":
                call = data.get("call") if isinstance(data.get("call"), dict) else data
                tname = str(call.get("name") or call.get("toolName") or "tool")
                tid = str(call.get("id") or call.get("callId") or "")
                if tid:
                    tool_names_by_id[tid] = tname
                args_val = call.get("input") or call.get("arguments") or call.get("args")
                args_str = json.dumps(args_val, ensure_ascii=False) if isinstance(args_val, (dict, list)) else str(args_val or "")
                if len(args_str) > 1200:
                    args_str = args_str[:1200] + "... (truncated)"
                events.append({
                    "seq": _safe_int(ev.get("seq")),
                    "role": "tool_call",
                    "timestamp": ts_str,
                    "tool_name": tname,
                    "tool_id": tid,
                    "content": args_str,
                })
            elif ev_type == "tool/result":
                res = data.get("result") if isinstance(data.get("result"), dict) else data
                tid = str(data.get("callId") or res.get("callId") or res.get("id") or "")
                tname = str(data.get("name") or res.get("name") or tool_names_by_id.get(tid) or "tool")
                out_val = res.get("output") if "output" in res else res.get("content", res)
                if isinstance(out_val, list):
                    out_str = _extract_text_blocks(out_val) or json.dumps(out_val, ensure_ascii=False)
                elif isinstance(out_val, dict):
                    out_str = json.dumps(out_val, ensure_ascii=False)
                else:
                    out_str = str(out_val or "")
                if len(out_str) > 1600:
                    out_str = out_str[:1600] + "... (truncated)"
                events.append({
                    "seq": _safe_int(ev.get("seq")),
                    "role": "tool_result",
                    "timestamp": ts_str,
                    "tool_name": tname,
                    "tool_id": tid,
                    "is_error": bool(data.get("isError") or res.get("isError")),
                    "content": out_str,
                })

    return {
        "session": {
            "session_id": sess.session_id,
            "title": sess.title,
            "user_key": sess.user_key,
            "user_id": sess.user_id,
            "username": sess.username,
            "email": sess.email,
            "role": sess.role,
            "cwd": sess.cwd,
            "created_at": sess.created_at.isoformat() if sess.created_at else None,
            "last_active_at": sess.last_active_at.isoformat() if sess.last_active_at else None,
            "step_count": sess.step_count,
            "turn_count": sess.turn_count,
            "input_tokens": sess.input_tokens,
            "cache_read_tokens": sess.cache_read_tokens,
            "cache_write_tokens": sess.cache_write_tokens,
            "output_tokens": sess.output_tokens,
            "non_cache_total": sess.non_cache_total,
            "grand_total": sess.grand_total,
            "cache_hit_rate": sess.cache_hit_rate,
            "providers": sorted(sess.providers),
            "models": sorted(sess.models),
        },
        "events": events,
    }


def export_overview_csv(overview: dict[str, Any], export_type: str = "buckets") -> str:
    """Export time-bucket, user, or model statistics as UTF-8 BOM CSV string."""
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)

    if export_type == "users":
        writer.writerow([
            "Username", "Email", "Role", "Sessions", "Steps",
            "Input Tokens", "Cache Read Tokens", "Cache Hit Rate (%)",
            "Output Tokens", "Non-Cache Total", "Grand Total", "Share (%)", "Models", "Last Active",
        ])
        for u in overview.get("user_breakdown", []):
            writer.writerow([
                u["username"], u["email"], u["role"], u["conversations"], u["steps"],
                u["input_tokens"], u["cache_read_tokens"], f"{u['cache_hit_rate']:.2f}",
                u["output_tokens"], u["non_cache_total"], u["grand_total"],
                f"{u['share_pct']:.2f}", "; ".join(u["models"]), u["last_active_at"],
            ])
    elif export_type == "models":
        writer.writerow([
            "Provider", "Model", "Users", "Sessions", "Steps",
            "Input Tokens", "Cache Read Tokens", "Cache Hit Rate (%)",
            "Output Tokens", "Non-Cache Total", "Grand Total", "Share (%)", "Last Active",
        ])
        for m in overview.get("model_breakdown", []):
            writer.writerow([
                m["provider"], m["model"], m["users"], m["conversations"], m["steps"],
                m["input_tokens"], m["cache_read_tokens"], f"{m['cache_hit_rate']:.2f}",
                m["output_tokens"], m["non_cache_total"], m["grand_total"],
                f"{m['share_pct']:.2f}", m["last_active_at"],
            ])
    else:
        writer.writerow([
            "Time Bucket", "Sessions", "Steps",
            "Input Tokens", "Cache Read Tokens", "Cache Hit Rate (%)",
            "Output Tokens", "Non-Cache Total", "Grand Total",
        ])
        for b in overview.get("buckets", []):
            writer.writerow([
                b["bucket_label"], b["conversations"], b["steps"],
                b["input_tokens"], b["cache_read_tokens"], f"{b['cache_hit_rate']:.2f}",
                b["output_tokens"], b["non_cache_total"], b["grand_total"],
            ])

    return buf.getvalue()
