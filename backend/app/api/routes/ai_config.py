import ipaddress
import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.ai_config import AiProviderConfig, AiSystemSetting
from app.models.user import User

router = APIRouter(prefix="/ai-config", tags=["ai-config"])

CHIPAGENT_INTERNAL_URL = os.environ.get("CHIPAGENT_INTERNAL_URL", "http://host.docker.internal:1234")
ANTIGRAVITY_API_KEY = os.environ.get("ANTIGRAVITY_API_KEY", "").strip()
SNAPSHOT_FILE = "/app/temp/chipagent_snapshot.json"

DEFAULT_HALO_MODELS = [
    {
        "id": "glm-5.2",
        "contextWindow": 205000,
        "maxTokens": 32000,
        "reasoning": True,
        "vision": False,
    }
]

DEFAULT_DEEPSEEK_MODELS = [
    {
        "id": "deepseek-chat",
        "contextWindow": 128000,
        "maxTokens": 16000,
        "reasoning": False,
        "vision": False,
    },
    {
        "id": "deepseek-reasoner",
        "contextWindow": 128000,
        "maxTokens": 32000,
        "reasoning": True,
        "vision": False,
    },
]


def _infer_model_vision(model_id: str, explicit_val: Any = None) -> bool:
    """Resolve whether a model supports native image input from explicit flag or model ID."""
    if isinstance(explicit_val, bool):
        return explicit_val
    low = (model_id or "").strip().lower()
    if not low:
        return False
    if any(tok in low for tok in ("-vl", "vision", "pixtral", "llava", "glm-4v", "glm-ocr")):
        return True
    if any(tok in low for tok in ("gemini", "claude-3", "claude-4", "claude-opus", "claude-sonnet", "claude-haiku", "gpt-4o", "gpt-4.1", "gpt-5", "qwen36", "qwen38")):
        return True
    return False


def _mask_key(val: Optional[str]) -> str:
    """Mask sensitive API keys for frontend display while preserving prefix."""
    if not val:
        return ""
    val = val.strip()
    if len(val) <= 6:
        return "***"
    return f"{val[:4]}***{val[-2:]}"


def _read_snapshot() -> Dict[str, Any]:
    """Read local fallback snapshot of skills, program index, and evolution metadata."""
    try:
        if os.path.exists(SNAPSHOT_FILE):
            with open(SNAPSHOT_FILE, "r", encoding="utf-8") as handle:
                return json.load(handle)
    except Exception as exc:
        print(f"[ai_config] Warning: Failed to read local snapshot: {exc}")
    return {}


def _write_snapshot(data: Dict[str, Any]) -> None:
    """Persist local fallback snapshot of skills, program index, and evolution metadata."""
    try:
        os.makedirs(os.path.dirname(SNAPSHOT_FILE), exist_ok=True)
        with open(SNAPSHOT_FILE, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(f"[ai_config] Warning: Failed to write local snapshot: {exc}")


def _ensure_defaults(db: Session) -> AiSystemSetting:
    """Ensure default provider rows and global AI system setting row exist in PostgreSQL."""
    sys_cfg = db.query(AiSystemSetting).first()
    if not sys_cfg:
        snap = _read_snapshot()
        init_cfg = snap.get("config", {})
        agent_cfg = init_cfg.get("agent", {}) or {}
        vision_cfg = init_cfg.get("vision_api", {}) or {}
        sys_cfg = AiSystemSetting(
            agent_name=init_cfg.get("agent_name") or "ChipAgent",
            system_prompt=init_cfg.get("system_prompt") or "",
            temperature=str(init_cfg.get("temperature") or "0.7"),
            compress_threshold=float(agent_cfg.get("compress_threshold", 1.0)),
            max_rounds=int(agent_cfg.get("max_rounds", 20)),
            max_execution_time=int(agent_cfg.get("max_execution_time", 300)),
            tool_timeout=int(agent_cfg.get("tool_timeout", 30)),
            context_max_tokens=int(agent_cfg.get("context_max_tokens", 80000)),
            nas_root=init_cfg.get("programRoot") or r"\\192.168.1.111\Tester",
            vision_enabled=bool(vision_cfg.get("enabled", True)),
            vision_url=vision_cfg.get("url") or "http://192.168.12.170:8083/v1",
            vision_model=vision_cfg.get("model") or "glm-ocr",
            vision_key=vision_cfg.get("key") or "",
            tools_enabled_json=json.dumps(init_cfg.get("tools_enabled") or {}),
            skills_enabled_json="{}",
        )
        db.add(sys_cfg)
        db.commit()
        db.refresh(sys_cfg)

    has_any_provider = db.query(AiProviderConfig).first() is not None
    if not has_any_provider:
        snap = _read_snapshot()
        init_cfg = snap.get("config", {})
        halo_provider = AiProviderConfig(
            user_id=None,
            provider_key="halomicro",
            display_name="Halo Intranet AI Studio",
            base_url=init_cfg.get("api_url") or "http://aistudio.halomicro.com/v1",
            api_key=init_cfg.get("api_key") or "",
            models_json=json.dumps(DEFAULT_HALO_MODELS),
            is_default=True,
            enabled=True,
        )
        deepseek_provider = AiProviderConfig(
            user_id=None,
            provider_key="deepseek",
            display_name="DeepSeek Official API",
            base_url="https://api.deepseek.com/v1",
            api_key="",
            models_json=json.dumps(DEFAULT_DEEPSEEK_MODELS),
            is_default=False,
            enabled=True,
        )
        db.add(halo_provider)
        db.add(deepseek_provider)
        db.commit()
    else:
        legacy_ag = (
            db.query(AiProviderConfig)
            .filter(
                AiProviderConfig.provider_key == "antigravity",
                AiProviderConfig.display_name == "Antigravity Manager",
            )
            .all()
        )
        if legacy_ag:
            for item in legacy_ag:
                item.display_name = "Antigravity"
            db.commit()

    return sys_cfg


def _sync_to_chipagent(payload: Dict[str, Any], endpoint: str = "/api/config", method: str = "PUT") -> Dict[str, Any]:
    """Synchronize configuration updates with the local ChipAgent backend service if online."""
    url = f"{CHIPAGENT_INTERNAL_URL.rstrip('/')}{endpoint}"
    try:
        data_bytes = json.dumps(payload).encode("utf-8") if method.upper() in ("PUT", "POST") else None
        req = urllib.request.Request(
            url,
            data=data_bytes,
            headers={"Content-Type": "application/json"},
            method=method.upper(),
        )
        with urllib.request.urlopen(req, timeout=25.0) as resp:
            if resp.status < 400:
                return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        print(f"[ai_config] Info: ChipAgent sync skipped for {endpoint}: {exc}")
    return {}


def _fetch_from_chipagent(endpoint: str, timeout: float = 4.0) -> Optional[Any]:
    """Fetch live metadata from the local ChipAgent backend service if online."""
    url = f"{CHIPAGENT_INTERNAL_URL.rstrip('/')}{endpoint}"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except Exception:
        pass
    return None


def _serialize_provider(row: AiProviderConfig, current_user_id: int) -> Dict[str, Any]:
    """Convert an AiProviderConfig row into a frontend-safe dictionary."""
    models = _parse_models_json(row.models_json)
    return {
        "id": row.id,
        "user_id": row.user_id,
        "scope": "personal" if row.user_id == current_user_id else "public",
        "provider_key": row.provider_key,
        "display_name": row.display_name,
        "base_url": row.base_url,
        "has_api_key": bool(row.api_key and row.api_key.strip()),
        "api_key_masked": _mask_key(row.api_key),
        "models": models,
        "is_default": bool(row.is_default),
        "enabled": bool(row.enabled),
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


class ProviderUpsertBody(BaseModel):
    provider_key: str
    display_name: str
    base_url: str
    api_key: Optional[str] = None
    models: List[Dict[str, Any]] = []
    is_default: bool = False
    enabled: bool = True
    scope: str = "personal"


class DiscoverModelsBody(BaseModel):
    base_url: str
    api_key: Optional[str] = ""
    provider_id: Optional[int] = None


class VisionConfigBody(BaseModel):
    enabled: bool = True
    url: str = "http://192.168.12.170:8083/v1"
    model: str = "glm-ocr"
    key: Optional[str] = None


class ProgramIndexBody(BaseModel):
    nas_root: str


class SkillSaveBody(BaseModel):
    name: str
    content: str
    enabled: bool = True


class SkillToggleBody(BaseModel):
    skills_enabled: Dict[str, bool]


class ToolsToggleBody(BaseModel):
    tools_enabled: Dict[str, bool]


class AgentSettingsBody(BaseModel):
    agent_name: str
    system_prompt: str
    temperature: str = "0.7"
    compress_threshold: float = 1.0
    max_rounds: int = 20
    max_execution_time: int = 300
    tool_timeout: int = 30
    context_max_tokens: int = 80000


def _require_admin(current_user: User) -> None:
    """Ensure only administrator accounts can access or modify system-level AI settings."""
    if current_user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Only administrators can access or modify system-level AI settings",
        )


@router.get("/overview")
def get_ai_config_overview(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieve AI settings overview; non-admins only see their personal provider configurations."""
    sys_cfg = _ensure_defaults(db)
    is_admin = current_user.role == "admin"

    provider_query = db.query(AiProviderConfig)
    if is_admin:
        provider_query = provider_query.filter(
            or_(
                AiProviderConfig.user_id == current_user.id,
                AiProviderConfig.user_id.is_(None),
            )
        )
    else:
        provider_query = provider_query.filter(AiProviderConfig.user_id == current_user.id)

    rows = provider_query.order_by(AiProviderConfig.id.asc()).all()
    providers = [_serialize_provider(r, current_user.id) for r in rows]

    base_user = {
        "id": current_user.id,
        "username": current_user.username,
        "role": current_user.role,
    }
    if not is_admin:
        return {
            "current_user": base_user,
            "providers": providers,
            "vision": None,
            "program_index": None,
            "skills": [],
            "tools_enabled": {},
            "agent": None,
            "evolution": None,
        }

    snap = _read_snapshot()

    try:
        tools_enabled = json.loads(sys_cfg.tools_enabled_json or "{}")
    except Exception:
        tools_enabled = {}

    try:
        skills_enabled = json.loads(sys_cfg.skills_enabled_json or "{}")
    except Exception:
        skills_enabled = {}

    live_index = _fetch_from_chipagent("/api/programs/index-info", timeout=2.5)
    live_rebuild = _fetch_from_chipagent("/api/programs/rebuild-status", timeout=2.0)
    if live_index and isinstance(live_index, dict) and not live_index.get("error"):
        snap["program_index"] = live_index
        _write_snapshot(snap)
    else:
        live_index = snap.get("program_index") or {
            "count": 862,
            "built_at": "2026-09-07 11:39:27",
            "incremental": False,
        }

    live_skills = _fetch_from_chipagent("/api/config/skills-detail", timeout=2.5)
    if live_skills and isinstance(live_skills, list):
        snap["skills"] = live_skills
        _write_snapshot(snap)
    else:
        live_skills = snap.get("skills") or []

    skills_out = []
    for item in live_skills:
        sname = item.get("name", "")
        skills_out.append({
            "name": sname,
            "desc": item.get("desc", ""),
            "content": item.get("content", ""),
            "enabled": skills_enabled.get(sname, True),
            "is_auto": bool(sname.startswith("auto-") or "search_program" in sname),
        })

    live_evo = _fetch_from_chipagent("/api/agent/evolution", timeout=2.5)
    if live_evo and isinstance(live_evo, dict) and live_evo.get("ok"):
        snap["evolution"] = live_evo
        _write_snapshot(snap)
    else:
        live_evo = snap.get("evolution") or {
            "ok": True,
            "last_scan": "2026-11-12 18:29",
            "total_scans": 74,
            "auto_skills": [],
            "lessons": [],
            "operation_stats": {},
        }

    return {
        "current_user": base_user,
        "providers": providers,
        "vision": {
            "enabled": bool(sys_cfg.vision_enabled),
            "url": sys_cfg.vision_url or "http://192.168.12.170:8083/v1",
            "model": sys_cfg.vision_model or "glm-ocr",
            "has_key": bool(sys_cfg.vision_key and sys_cfg.vision_key.strip()),
            "key_masked": _mask_key(sys_cfg.vision_key),
        },
        "program_index": {
            "nas_root": sys_cfg.nas_root or r"\\192.168.1.111\Tester",
            "count": live_index.get("count", 862),
            "built_at": live_index.get("built_at", ""),
            "scan_progress": live_rebuild or {"running": False},
        },
        "skills": skills_out,
        "tools_enabled": tools_enabled,
        "agent": {
            "agent_name": sys_cfg.agent_name or "ChipAgent",
            "system_prompt": sys_cfg.system_prompt or "",
            "temperature": sys_cfg.temperature or "0.7",
            "compress_threshold": float(sys_cfg.compress_threshold if sys_cfg.compress_threshold is not None else 1.0),
            "max_rounds": int(sys_cfg.max_rounds or 20),
            "max_execution_time": int(sys_cfg.max_execution_time or 300),
            "tool_timeout": int(sys_cfg.tool_timeout or 30),
            "context_max_tokens": int(sys_cfg.context_max_tokens or 80000),
        },
        "evolution": live_evo,
    }


def _sanitize_route_segment(val: str) -> str:
    """Normalize a provider_key into a safe ASCII DSH route segment."""
    clean = re.sub(r"[^a-zA-Z0-9_]+", "_", (val or "").strip()).strip("_").lower()
    return clean or "custom"


def _parse_models_json(raw: Optional[str]) -> List[Dict[str, Any]]:
    """Parse stored models JSON and retain entries with non-empty string IDs."""
    try:
        parsed = json.loads(raw or "[]")
    except Exception:
        return []
    if not isinstance(parsed, list):
        return []
    result: List[Dict[str, Any]] = []
    for item in parsed:
        if isinstance(item, dict):
            mid = str(item.get("id") or "").strip()
            if mid:
                result.append({
                    "id": mid,
                    "contextWindow": int(item.get("contextWindow") or 128000),
                    "maxTokens": int(item.get("maxTokens") or 16000),
                    "reasoning": bool(item.get("reasoning", True)),
                    "vision": _infer_model_vision(mid, item.get("vision")),
                })
    return result


def sync_all_providers_to_chipagent(db: Session) -> bool:
    """Sync all enabled public and personal provider catalogs to ChipAgent DSH routing."""
    rows = db.query(AiProviderConfig).order_by(AiProviderConfig.id.asc()).all()

    eligible: List[tuple[AiProviderConfig, List[Dict[str, Any]]]] = []
    for row in rows:
        if not bool(row.enabled):
            continue
        models = _parse_models_json(row.models_json)
        if not models:
            continue
        eligible.append((row, models))

    # Pick primary public row to own the canonical 'halo' route key for backward compatibility.
    primary_public_id: Optional[int] = None
    for row, _ in eligible:
        if row.user_id is None and bool(row.is_default):
            primary_public_id = row.id
            break
    if primary_public_id is None:
        for row, _ in eligible:
            if row.user_id is None and (row.provider_key or "").strip().lower() == "halomicro":
                primary_public_id = row.id
                break
    if primary_public_id is None:
        for row, _ in eligible:
            if row.user_id is None:
                primary_public_id = row.id
                break

    catalog_items: List[Dict[str, Any]] = []
    default_model = "glm-5.2"
    for row, models in eligible:
        safe_key = _sanitize_route_segment(row.provider_key)
        if row.user_id is None:
            if row.id == primary_public_id:
                route_key = "halo"
                default_model = models[0]["id"]
            else:
                route_key = f"pub_{row.id}_{safe_key}"
        else:
            # Personal provider routes must carry u{user_id}_ prefix for strict DSH user isolation.
            route_key = f"u{row.user_id}_{row.id}_{safe_key}"

        effective_key = (row.api_key or "").strip()
        if not effective_key and (row.provider_key or "").strip().lower() == "antigravity":
            effective_key = ANTIGRAVITY_API_KEY

        catalog_items.append({
            "route_key": route_key,
            "provider_id": row.id,
            "user_id": row.user_id,
            "provider_key": row.provider_key,
            "display_name": row.display_name,
            "base_url": (row.base_url or "").strip(),
            "api_key": effective_key,
            "models": models,
            "is_default": bool(row.is_default),
            "enabled": True,
        })

    resp = _sync_to_chipagent(
        {
            "providers_catalog": catalog_items,
            "default_route": "halo",
            "default_model": default_model,
        },
        endpoint="/api/config/providers-catalog",
        method="PUT",
    )
    return bool(resp.get("ok"))


@router.post("/providers")
def create_provider(
    body: ProviderUpsertBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create an LLM provider configuration or overwrite an existing matching provider in place."""
    _ensure_defaults(db)
    is_admin = current_user.role == "admin"
    if not is_admin and body.scope == "public":
        raise HTTPException(
            status_code=403,
            detail="Only administrators can create public shared provider configurations",
        )

    target_user_id = None if (is_admin and body.scope == "public") else current_user.id
    clean_key = body.provider_key.strip() or "custom"
    clean_name = body.display_name.strip() or clean_key
    clean_url = body.base_url.strip()
    clean_api_key = (body.api_key or "").strip()

    visible_filter = (
        or_(
            AiProviderConfig.user_id == current_user.id,
            AiProviderConfig.user_id.is_(None),
        )
        if is_admin
        else (AiProviderConfig.user_id == current_user.id)
    )

    matching_rows = (
        db.query(AiProviderConfig)
        .filter(
            visible_filter,
            or_(
                func.lower(AiProviderConfig.provider_key) == clean_key.lower(),
                func.lower(AiProviderConfig.display_name) == clean_name.lower(),
            ),
        )
        .order_by(AiProviderConfig.id.asc())
        .all()
    )

    if body.is_default:
        db.query(AiProviderConfig).filter(visible_filter).update(
            {"is_default": False},
            synchronize_session=False,
        )

    if matching_rows:
        preferred = next((r for r in matching_rows if r.user_id == target_user_id), matching_rows[0])
        row = preferred
        for dup in matching_rows:
            if dup.id != row.id:
                if not row.api_key and dup.api_key:
                    row.api_key = dup.api_key
                db.delete(dup)

        row.user_id = target_user_id
        row.provider_key = clean_key
        row.display_name = clean_name
        row.base_url = clean_url or row.base_url
        if clean_api_key and "***" not in clean_api_key:
            row.api_key = clean_api_key
        if body.models is not None:
            row.models_json = json.dumps(body.models)
        row.is_default = body.is_default
        row.enabled = body.enabled
        row.updated_at = datetime.now(timezone.utc)
    else:
        row = AiProviderConfig(
            user_id=target_user_id,
            provider_key=clean_key,
            display_name=clean_name,
            base_url=clean_url,
            api_key=clean_api_key if "***" not in clean_api_key else "",
            models_json=json.dumps(body.models or []),
            is_default=body.is_default,
            enabled=body.enabled,
        )
        db.add(row)

    db.commit()
    db.refresh(row)

    synced = sync_all_providers_to_chipagent(db)
    out = _serialize_provider(row, current_user.id)
    out["synced_to_engine"] = synced
    return out


@router.put("/providers/{provider_id}")
def update_provider(
    provider_id: int,
    body: ProviderUpsertBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update an existing LLM provider configuration in place without creating duplicate entries."""
    row = db.query(AiProviderConfig).filter(AiProviderConfig.id == provider_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Provider configuration not found")

    is_admin = current_user.role == "admin"
    if row.user_id is not None and row.user_id != current_user.id and not is_admin:
        raise HTTPException(status_code=403, detail="Not authorized to modify this provider configuration")

    if not is_admin and body.scope == "public":
        raise HTTPException(
            status_code=403,
            detail="Only administrators can save public shared provider configurations",
        )

    clean_key = body.provider_key.strip() or row.provider_key
    clean_name = body.display_name.strip() or row.display_name

    if is_admin:
        target_user_id = None if body.scope == "public" else current_user.id
        row.user_id = target_user_id
        visible_filter = or_(
            AiProviderConfig.user_id == current_user.id,
            AiProviderConfig.user_id.is_(None),
        )
    else:
        if row.user_id is None:
            existing_personal = (
                db.query(AiProviderConfig)
                .filter(
                    AiProviderConfig.user_id == current_user.id,
                    or_(
                        func.lower(AiProviderConfig.provider_key) == clean_key.lower(),
                        func.lower(AiProviderConfig.display_name) == clean_name.lower(),
                    ),
                )
                .first()
            )
            if existing_personal:
                row = existing_personal
            else:
                row = AiProviderConfig(
                    user_id=current_user.id,
                    provider_key=clean_key,
                    display_name=clean_name,
                    base_url=body.base_url.strip() or row.base_url,
                    api_key="",
                    models_json=row.models_json,
                    is_default=body.is_default,
                    enabled=body.enabled,
                )
                db.add(row)
                db.flush()
        visible_filter = AiProviderConfig.user_id == current_user.id

    # Merge and clean up any duplicate provider entries sharing the same key or display name.
    duplicate_rows = (
        db.query(AiProviderConfig)
        .filter(
            visible_filter,
            AiProviderConfig.id != row.id,
            or_(
                func.lower(AiProviderConfig.provider_key) == clean_key.lower(),
                func.lower(AiProviderConfig.display_name) == clean_name.lower(),
            ),
        )
        .all()
    )
    for dup in duplicate_rows:
        if not row.api_key and dup.api_key:
            row.api_key = dup.api_key
        db.delete(dup)

    if body.is_default:
        db.query(AiProviderConfig).filter(
            visible_filter,
            AiProviderConfig.id != row.id,
        ).update(
            {"is_default": False},
            synchronize_session=False,
        )

    row.provider_key = clean_key
    row.display_name = clean_name
    row.base_url = body.base_url.strip() or row.base_url
    if body.api_key is not None and body.api_key.strip() and "***" not in body.api_key:
        row.api_key = body.api_key.strip()
    if body.models is not None:
        row.models_json = json.dumps(body.models)
    row.is_default = body.is_default
    row.enabled = body.enabled
    row.updated_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(row)

    synced = sync_all_providers_to_chipagent(db)
    out = _serialize_provider(row, current_user.id)
    out["synced_to_engine"] = synced
    return out


@router.delete("/providers/{provider_id}")
def delete_provider(
    provider_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete an LLM provider configuration and refresh ChipAgent routing."""
    row = db.query(AiProviderConfig).filter(AiProviderConfig.id == provider_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Provider configuration not found")

    is_admin = current_user.role == "admin"
    if row.user_id is None and not is_admin:
        raise HTTPException(status_code=403, detail="Only administrators can delete public shared providers")
    if row.user_id is not None and row.user_id != current_user.id and not is_admin:
        raise HTTPException(status_code=403, detail="Not authorized to delete this provider")

    db.delete(row)
    db.commit()
    sync_all_providers_to_chipagent(db)
    return {"ok": True, "deleted_id": provider_id}


def _extract_http_error_detail(http_err: urllib.error.HTTPError) -> str:
    """Extract a concise diagnostic message from an HTTP error response body."""
    base_msg = f"HTTP {http_err.code}: {http_err.reason}"
    try:
        raw_body = http_err.read().decode("utf-8", errors="ignore").strip()
    except Exception:
        return base_msg
    if not raw_body:
        return base_msg

    try:
        parsed = json.loads(raw_body)
        if isinstance(parsed, dict):
            err_obj = parsed.get("error")
            if isinstance(err_obj, dict) and err_obj.get("message"):
                return f"{base_msg} ({str(err_obj['message'])[:180]})"
            if parsed.get("message"):
                return f"{base_msg} ({str(parsed['message'])[:180]})"
    except Exception:
        pass

    title_match = re.search(r"<title>(.*?)</title>", raw_body, flags=re.IGNORECASE | re.DOTALL)
    if title_match:
        title_text = re.sub(r"\s+", " ", title_match.group(1)).strip()
        if title_text:
            return f"{base_msg} ({title_text[:180]})"

    snippet = re.sub(r"\s+", " ", raw_body)[:180]
    return f"{base_msg} ({snippet})"


def _probe_models_url(
    url: str,
    headers: Dict[str, str],
    bypass_proxy: bool = False,
) -> Dict[str, Any]:
    """Execute a GET request to an OpenAI-compatible /models endpoint."""
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers=headers, method="GET")
        if bypass_proxy:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            resp_ctx = opener.open(req, timeout=12.0)
        else:
            resp_ctx = urllib.request.urlopen(req, timeout=12.0)
        with resp_ctx as resp:
            latency = round(time.time() - t0, 2)
            payload = json.loads(resp.read().decode("utf-8"))
        raw_models = payload.get("data", []) if isinstance(payload, dict) else []
        model_ids = [str(m.get("id")) for m in raw_models if isinstance(m, dict) and m.get("id")]
        return {
            "ok": True,
            "latency": latency,
            "models": model_ids,
        }
    except urllib.error.HTTPError as http_err:
        latency = round(time.time() - t0, 2)
        return {
            "ok": False,
            "status_code": http_err.code,
            "error": _extract_http_error_detail(http_err),
            "latency": latency,
            "models": [],
        }
    except Exception as exc:
        latency = round(time.time() - t0, 2)
        return {
            "ok": False,
            "status_code": None,
            "error": str(exc),
            "latency": latency,
            "models": [],
        }


def _resolve_private_ip_url(target_url: str) -> Optional[str]:
    """Resolve hostname to a private IP URL to bypass transparent domain-based proxies."""
    parsed = urllib.parse.urlparse(target_url)
    host = parsed.hostname
    if not host:
        return None
    try:
        # Already an IP literal; no DNS fallback needed.
        ipaddress.ip_address(host)
        return None
    except ValueError:
        pass

    try:
        resolved_ip = socket.gethostbyname(host)
        if not ipaddress.ip_address(resolved_ip).is_private:
            return None
    except Exception:
        return None

    netloc = f"{resolved_ip}:{parsed.port}" if parsed.port else resolved_ip
    return urllib.parse.urlunparse(parsed._replace(netloc=netloc))


@router.post("/providers/discover-models")
def discover_models(
    body: DiscoverModelsBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Probe an OpenAI-compatible /models endpoint and return discovered model IDs."""
    base_url = (body.base_url or "").strip().rstrip("/")
    if not base_url:
        raise HTTPException(status_code=400, detail="Base URL is required")

    api_key = (body.api_key or "").strip()
    if ("***" in api_key or not api_key) and body.provider_id:
        row = db.query(AiProviderConfig).filter(AiProviderConfig.id == body.provider_id).first()
        if row and row.api_key and (
            row.user_id == current_user.id
            or (row.user_id is None and current_user.role == "admin")
        ):
            api_key = row.api_key.strip()

    headers: Dict[str, str] = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    target_url = f"{base_url}/models"
    result = _probe_models_url(target_url, headers, bypass_proxy=False)

    # Docker Desktop on Windows may route intranet domains through a host proxy;
    # fall back to the resolved private IP when primary probe fails with transport/proxy errors.
    if not result["ok"] and result.get("status_code") in (None, 400, 502, 503, 504):
        direct_ip_url = _resolve_private_ip_url(target_url)
        if direct_ip_url:
            fallback_res = _probe_models_url(direct_ip_url, headers, bypass_proxy=True)
            if fallback_res["ok"]:
                result = fallback_res

    result.pop("status_code", None)
    return result


@router.put("/vision")
def save_vision_config(
    body: VisionConfigBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Save Vision OCR model configuration and sync to ChipAgent."""
    _require_admin(current_user)
    sys_cfg = _ensure_defaults(db)
    sys_cfg.vision_enabled = body.enabled
    sys_cfg.vision_url = body.url.strip()
    sys_cfg.vision_model = body.model.strip()
    if body.key is not None and "***" not in body.key:
        sys_cfg.vision_key = body.key.strip()
    sys_cfg.updated_at = datetime.now(timezone.utc)
    db.commit()

    vision_payload: Dict[str, Any] = {
        "enabled": sys_cfg.vision_enabled,
        "url": sys_cfg.vision_url,
        "model": sys_cfg.vision_model,
    }
    if sys_cfg.vision_key:
        vision_payload["key"] = sys_cfg.vision_key
    _sync_to_chipagent({"vision_api": vision_payload}, endpoint="/api/config", method="PUT")

    return {
        "ok": True,
        "vision": {
            "enabled": bool(sys_cfg.vision_enabled),
            "url": sys_cfg.vision_url,
            "model": sys_cfg.vision_model,
            "has_key": bool(sys_cfg.vision_key),
            "key_masked": _mask_key(sys_cfg.vision_key),
        },
    }


@router.put("/program-index")
def save_program_index_config(
    body: ProgramIndexBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Save NAS test program root directory path."""
    _require_admin(current_user)
    sys_cfg = _ensure_defaults(db)
    sys_cfg.nas_root = body.nas_root.strip()
    sys_cfg.updated_at = datetime.now(timezone.utc)
    db.commit()

    _sync_to_chipagent({"programRoot": sys_cfg.nas_root}, endpoint="/api/config", method="PUT")
    return {"ok": True, "nas_root": sys_cfg.nas_root}


@router.post("/program-index/rescan")
def trigger_program_index_rescan(
    incremental: bool = True,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Trigger background rescan of the NAS ATE test program repository."""
    _require_admin(current_user)
    _ensure_defaults(db)
    res = _sync_to_chipagent({}, endpoint=f"/api/programs/rebuild?incremental={'true' if incremental else 'false'}", method="POST")
    return {
        "ok": True,
        "running": res.get("running", True),
        "details": res,
    }


@router.post("/skills")
def save_skill(
    body: SkillSaveBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create or update a Markdown skill definition."""
    _require_admin(current_user)
    sys_cfg = _ensure_defaults(db)
    skill_name = body.name.strip().replace(".md", "")
    if not skill_name:
        raise HTTPException(status_code=400, detail="Skill name cannot be empty")

    first_desc = ""
    for line in (body.content or "").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and not s.startswith("---"):
            first_desc = s[:80]
            break

    snap = _read_snapshot()
    skills_list = snap.get("skills") or []
    updated = False
    for item in skills_list:
        if item.get("name") == skill_name:
            item["content"] = body.content
            item["desc"] = first_desc or item.get("desc", "")
            updated = True
            break
    if not updated:
        skills_list.append({
            "name": skill_name,
            "desc": first_desc,
            "content": body.content,
        })
    snap["skills"] = skills_list
    _write_snapshot(snap)

    try:
        skills_enabled = json.loads(sys_cfg.skills_enabled_json or "{}")
    except Exception:
        skills_enabled = {}
    skills_enabled[skill_name] = body.enabled
    sys_cfg.skills_enabled_json = json.dumps(skills_enabled)
    db.commit()

    _sync_to_chipagent(
        {"name": skill_name, "content": body.content},
        endpoint="/api/config/skills-detail",
        method="POST",
    )

    return {"ok": True, "name": skill_name}


@router.put("/skills/toggle")
def toggle_skills(
    body: SkillToggleBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update enabled/disabled map for AI skills."""
    _require_admin(current_user)
    sys_cfg = _ensure_defaults(db)
    sys_cfg.skills_enabled_json = json.dumps(body.skills_enabled or {})
    sys_cfg.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"ok": True, "skills_enabled": body.skills_enabled}


@router.delete("/skills/{skill_name}")
def delete_skill(
    skill_name: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a skill definition by name."""
    _require_admin(current_user)
    _ensure_defaults(db)
    snap = _read_snapshot()
    skills_list = [s for s in (snap.get("skills") or []) if s.get("name") != skill_name]
    snap["skills"] = skills_list
    _write_snapshot(snap)

    _sync_to_chipagent({}, endpoint=f"/api/config/skills-detail/{skill_name}", method="DELETE")
    return {"ok": True, "deleted": skill_name}


@router.put("/tools/toggle")
def toggle_tools(
    body: ToolsToggleBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Save MCP plugin tool enabled/disabled states and sync to ChipAgent."""
    _require_admin(current_user)
    sys_cfg = _ensure_defaults(db)
    sys_cfg.tools_enabled_json = json.dumps(body.tools_enabled or {})
    sys_cfg.updated_at = datetime.now(timezone.utc)
    db.commit()

    _sync_to_chipagent({"tools_enabled": body.tools_enabled}, endpoint="/api/config/tools", method="PUT")
    return {"ok": True, "tools_enabled": body.tools_enabled}


@router.put("/agent")
def save_agent_settings(
    body: AgentSettingsBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Save Agent persona, prompt, temperature, context compression, and execution limits."""
    _require_admin(current_user)
    if not 0.3 <= body.compress_threshold <= 1.0:
        raise HTTPException(status_code=400, detail="compress_threshold must be between 0.3 and 1.0")

    sys_cfg = _ensure_defaults(db)
    sys_cfg.agent_name = body.agent_name.strip() or "ChipAgent"
    sys_cfg.system_prompt = body.system_prompt
    sys_cfg.temperature = str(body.temperature).strip() or "0.7"
    sys_cfg.compress_threshold = float(body.compress_threshold)
    sys_cfg.max_rounds = int(body.max_rounds)
    sys_cfg.max_execution_time = int(body.max_execution_time)
    sys_cfg.tool_timeout = int(body.tool_timeout)
    sys_cfg.context_max_tokens = int(body.context_max_tokens)
    sys_cfg.updated_at = datetime.now(timezone.utc)
    db.commit()

    _sync_to_chipagent(
        {
            "agent_name": sys_cfg.agent_name,
            "system_prompt": sys_cfg.system_prompt,
            "temperature": sys_cfg.temperature,
            "compress_threshold": sys_cfg.compress_threshold,
        },
        endpoint="/api/config",
        method="PUT",
    )

    return {
        "ok": True,
        "agent": {
            "agent_name": sys_cfg.agent_name,
            "system_prompt": sys_cfg.system_prompt,
            "temperature": sys_cfg.temperature,
            "compress_threshold": sys_cfg.compress_threshold,
            "max_rounds": sys_cfg.max_rounds,
            "max_execution_time": sys_cfg.max_execution_time,
            "tool_timeout": sys_cfg.tool_timeout,
            "context_max_tokens": sys_cfg.context_max_tokens,
        },
    }


@router.post("/evolution/clear")
def clear_evolution_history(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Clear agent conversation memory and self-evolution operation history."""
    _require_admin(current_user)
    _ensure_defaults(db)
    _sync_to_chipagent({}, endpoint="/api/config/memory/clear-history", method="POST")
    snap = _read_snapshot()
    if "evolution" in snap and isinstance(snap["evolution"], dict):
        snap["evolution"]["operation_stats"] = {}
        snap["evolution"]["lessons"] = []
        _write_snapshot(snap)
    return {"ok": True}


class SkillMarketActionBody(BaseModel):
    file: str


@router.get("/skill-market")
def get_skill_market(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieve NAS skill marketplace items and installed status."""
    _require_admin(current_user)
    _ensure_defaults(db)
    snap = _read_snapshot()
    live_market = _fetch_from_chipagent("/api/config/skill-market", timeout=5.0)
    if live_market and isinstance(live_market, dict) and "items" in live_market:
        snap["skill_market"] = live_market
        _write_snapshot(snap)
        return live_market
    return snap.get("skill_market") or {
        "source": r"\\192.168.1.111\Tester\Chipagent\skills",
        "items": [],
        "error": "",
    }


@router.post("/skill-market/install")
def install_market_skill(
    body: SkillMarketActionBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Install or update a skill from the NAS skill marketplace."""
    _require_admin(current_user)
    _ensure_defaults(db)
    res = _sync_to_chipagent({"file": body.file}, endpoint="/api/config/skill-market/install", method="POST")
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Failed to install skill from market")
    return res


@router.post("/skill-market/uninstall")
def uninstall_market_skill(
    body: SkillMarketActionBody,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Uninstall an installed market skill."""
    _require_admin(current_user)
    _ensure_defaults(db)
    res = _sync_to_chipagent({"file": body.file}, endpoint="/api/config/skill-market/uninstall", method="POST")
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Failed to uninstall skill")
    return res
