"""Per-user workspace and DSH session isolation helpers for ChipAgent."""
from __future__ import annotations

import base64
import contextvars
import hashlib
import hmac
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Optional

from runtime_config import DATA_DIR, INSTALL_ROOT, WORKSPACE_DIR

logger = logging.getLogger("user_isolation")

ATE_JWT_SECRET = os.environ.get("ATE_JWT_SECRET") or os.environ.get(
    "SECRET_KEY", "chip-ate-analysis-system-secret-key-2026"
)
ATE_BACKEND_URL = (
    os.environ.get("ATE_BACKEND_URL")
    or os.environ.get("ATE_DB_API_URL")
    or "http://backend:8000"
).rstrip("/")

SESSION_COOKIE_NAME = "chipagent_ate_session"
SESSION_OWNERS_FILE = DATA_DIR / "session_owners.json"
SEED_WORKSPACE_DIR = INSTALL_ROOT / ".seed" / "workspace"

_TOKEN_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_TOKEN_CACHE_LOCK = threading.RLock()
_OWNERS_LOCK = threading.RLock()

_ACTIVE_USER_KEY: contextvars.ContextVar[str] = contextvars.ContextVar(
    "chipagent_active_user_key", default=""
)


def set_active_user_key(user_key: str) -> contextvars.Token[str]:
    """Bind the active user key to the current request context."""
    return _ACTIVE_USER_KEY.set(user_key or "")


def reset_active_user_key(token: contextvars.Token[str]) -> None:
    """Restore previous user key context."""
    _ACTIVE_USER_KEY.reset(token)


def get_active_user_key() -> str:
    """Return active user key from request context or empty string."""
    return _ACTIVE_USER_KEY.get()


def sanitize_user_key(user_id: int | str, username: str) -> str:
    """Build a collision-free filesystem-safe directory key for an ATE user."""
    raw_name = str(username or "").strip()
    ascii_part = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw_name).strip("_")
    suffix = ""
    if not ascii_part or ascii_part != raw_name:
        digest = hashlib.sha1(raw_name.encode("utf-8")).hexdigest()[:6]
        suffix = f"_{digest}" if ascii_part else f"user_{digest}"
    label = (ascii_part[:24] + suffix) if ascii_part else suffix
    return f"u{user_id}_{label}"


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _verify_hs256_jwt(token: str) -> Optional[dict[str, Any]]:
    """Verify an HS256 JWT without external dependencies."""
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        header = json.loads(_b64url_decode(parts[0]).decode("utf-8"))
        if header.get("alg") != "HS256":
            return None
        signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")
        expected_sig = hmac.new(
            ATE_JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256
        ).digest()
        provided_sig = _b64url_decode(parts[2])
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        payload = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
        exp = payload.get("exp")
        if exp is not None and float(exp) < time.time():
            return None
        return payload
    except Exception:
        return None


def verify_ate_bearer_token(token: str) -> Optional[dict[str, Any]]:
    """Validate an ATE access token via backend /api/auth/me with cached fallback."""
    clean = str(token or "").strip()
    if clean.lower().startswith("bearer "):
        clean = clean[7:].strip()
    if not clean:
        return None

    cache_key = hashlib.sha256(clean.encode("utf-8")).hexdigest()
    now = time.time()
    with _TOKEN_CACHE_LOCK:
        cached = _TOKEN_CACHE.get(cache_key)
        if cached and cached[0] > now:
            return dict(cached[1])

    payload = _verify_hs256_jwt(clean)
    if not payload or payload.get("type") != "access" or not payload.get("sub"):
        return None

    user_info: Optional[dict[str, Any]] = None
    try:
        import httpx

        with httpx.Client(timeout=5.0, trust_env=False) as client:
            resp = client.get(
                f"{ATE_BACKEND_URL}/api/auth/me",
                headers={"Authorization": f"Bearer {clean}"},
            )
        if resp.status_code == 200:
            data = resp.json()
            if data and data.get("is_active", True):
                uid = data.get("id")
                uname = str(data.get("username") or f"user_{uid}")
                user_info = {
                    "id": uid,
                    "username": uname,
                    "role": data.get("role", "user"),
                    "user_key": sanitize_user_key(uid, uname),
                }
        elif resp.status_code in (401, 403):
            return None
    except Exception as exc:
        logger.warning("Failed to verify token against ATE backend, using local JWT fallback: %s", exc)

    if user_info is None:
        uid = payload["sub"]
        uname = str(payload.get("username") or f"user_{uid}")
        user_info = {
            "id": uid,
            "username": uname,
            "role": payload.get("role", "user"),
            "user_key": sanitize_user_key(uid, uname),
        }

    with _TOKEN_CACHE_LOCK:
        _TOKEN_CACHE[cache_key] = (now + 60.0, dict(user_info))
        if len(_TOKEN_CACHE) > 512:
            expired = [k for k, v in _TOKEN_CACHE.items() if v[0] <= now]
            for k in expired:
                _TOKEN_CACHE.pop(k, None)

    return user_info


def sign_session_cookie(user_info: dict[str, Any], ttl_seconds: int = 86400) -> str:
    """Create an HMAC-signed cookie payload for the authenticated ATE user."""
    body = {
        "id": user_info["id"],
        "username": user_info["username"],
        "role": user_info.get("role", "user"),
        "user_key": user_info["user_key"],
        "exp": int(time.time()) + ttl_seconds,
    }
    raw = _b64url_encode(json.dumps(body, separators=(",", ":")).encode("utf-8"))
    sig = _b64url_encode(
        hmac.new(ATE_JWT_SECRET.encode("utf-8"), raw.encode("ascii"), hashlib.sha256).digest()
    )
    return f"{raw}.{sig}"


def verify_session_cookie(cookie_value: str) -> Optional[dict[str, Any]]:
    """Verify an HMAC-signed session cookie and return user info if valid."""
    if not cookie_value or "." not in cookie_value:
        return None
    try:
        raw, sig = cookie_value.split(".", 1)
        expected = hmac.new(
            ATE_JWT_SECRET.encode("utf-8"), raw.encode("ascii"), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(expected, _b64url_decode(sig)):
            return None
        data = json.loads(_b64url_decode(raw).decode("utf-8"))
        if float(data.get("exp", 0)) < time.time():
            return None
        if not data.get("user_key"):
            return None
        return data
    except Exception:
        return None


def resolve_user_from_connection(conn: Any) -> Optional[dict[str, Any]]:
    """Extract authenticated ATE user from HTTP Request or WebSocket headers/query/cookies."""
    auth_header = conn.headers.get("authorization", "")
    token_header = conn.headers.get("x-ate-token", "")
    query_token = conn.query_params.get("ate_token", "")
    for candidate in (auth_header, token_header, query_token):
        if candidate:
            user = verify_ate_bearer_token(candidate)
            if user:
                return user

    cookie_val = conn.cookies.get(SESSION_COOKIE_NAME, "")
    if cookie_val:
        return verify_session_cookie(cookie_val)
    return None


def get_user_workspace(user_key: str) -> Path:
    """Return and lazily initialize the isolated workspace directory for user_key."""
    ws = (WORKSPACE_DIR / "users" / user_key).resolve()
    if not ws.exists():
        ws.mkdir(parents=True, exist_ok=True)
        if SEED_WORKSPACE_DIR.is_dir():
            for item in SEED_WORKSPACE_DIR.iterdir():
                target = ws / item.name
                try:
                    if item.is_dir():
                        shutil.copytree(item, target, dirs_exist_ok=True)
                    else:
                        shutil.copy2(item, target)
                except Exception as exc:
                    logger.warning("Failed to seed workspace item %s for %s: %s", item.name, user_key, exc)
    return ws


def get_user_projects_dir(user_key: str) -> Path:
    """Return and ensure the isolated projects root directory for user_key."""
    proj_dir = (DATA_DIR / "users" / user_key / "projects").resolve()
    proj_dir.mkdir(parents=True, exist_ok=True)
    return proj_dir


def is_user_cwd(cwd: Optional[str], user_key: str) -> bool:
    """Return True when cwd is inside the user's isolated workspace or projects root."""
    if not cwd or not user_key:
        return False
    try:
        target = os.path.realpath(cwd)
    except Exception:
        return False
    allowed_roots = (
        os.path.realpath(get_user_workspace(user_key)),
        os.path.realpath(get_user_projects_dir(user_key)),
    )
    for root in allowed_roots:
        if target == root or target.startswith(root + os.sep):
            return True
    return False


def _load_owners() -> dict[str, str]:
    try:
        with open(SESSION_OWNERS_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_owners(owners: dict[str, str]) -> None:
    SESSION_OWNERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        prefix=".session-owners-", suffix=".tmp", dir=str(SESSION_OWNERS_FILE.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(owners, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, SESSION_OWNERS_FILE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def register_session_owner(session_id: str, user_key: str) -> None:
    """Persist session ownership mapping safely."""
    if not session_id or not user_key:
        return
    with _OWNERS_LOCK:
        owners = _load_owners()
        if owners.get(session_id) != user_key:
            owners[session_id] = user_key
            _save_owners(owners)


def get_session_owner(session_id: str) -> Optional[str]:
    """Return recorded owner user_key for session_id, if present."""
    if not session_id:
        return None
    with _OWNERS_LOCK:
        return _load_owners().get(session_id)


def is_session_owned_by(
    session_id: Optional[str], user_key: str, cwd: Optional[str] = None
) -> bool:
    """Check whether session_id belongs to user_key via explicit ownership or cwd prefix."""
    if not user_key:
        return False
    if session_id:
        recorded = get_session_owner(session_id)
        if recorded is not None:
            return recorded == user_key
    if cwd and is_user_cwd(cwd, user_key):
        if session_id:
            register_session_owner(session_id, user_key)
        return True
    return False


def filter_session_list(items: list[Any], user_key: str) -> list[Any]:
    """Filter DSH session/list summaries to sessions owned by user_key."""
    visible = []
    for item in items:
        if not isinstance(item, dict):
            continue
        sid = item.get("sessionId")
        cwd = item.get("cwd")
        if is_session_owned_by(sid, user_key, cwd):
            visible.append(item)
    return visible


def extract_session_ids(payload: Any) -> set[str]:
    """Recursively collect session identifiers referenced inside an RPC/WS JSON frame."""
    found: set[str] = set()
    if isinstance(payload, dict):
        for key in ("sessionId", "parentSessionId", "childSessionId"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                found.add(val.strip())
        for val in payload.values():
            if isinstance(val, (dict, list)):
                found.update(extract_session_ids(val))
    elif isinstance(payload, list):
        for item in payload:
            if isinstance(item, (dict, list)):
                found.update(extract_session_ids(item))
    return found


_PERSONAL_ROUTE_RE = re.compile(r"^u(\d+)_")


def _get_configured_route_keys() -> Optional[set[str]]:
    """Return active route_keys configured in config.json providers_catalog, or None if unavailable."""
    try:
        from services import config_service

        cfg = config_service.get_config()
        catalog = cfg.get("providers_catalog")
        if isinstance(catalog, list) and len(catalog) > 0:
            keys = {
                str(item.get("route_key") or "").strip()
                for item in catalog
                if isinstance(item, dict) and str(item.get("route_key") or "").strip()
            }
            if keys:
                return keys
    except Exception:
        pass
    return None


def is_provider_allowed_for_user(provider_id: Optional[str], user_id: Any) -> bool:
    """Return True when provider_id is actively configured as public or owned by user_id."""
    pid = str(provider_id or "").strip()
    if not pid:
        return True

    active_routes = _get_configured_route_keys()
    if active_routes is not None:
        if pid not in active_routes:
            return False
    elif pid == "deepseek-official":
        return False

    match = _PERSONAL_ROUTE_RE.match(pid)
    if not match:
        return True
    try:
        return int(match.group(1)) == int(user_id)
    except (TypeError, ValueError):
        return False


def extract_requested_provider(payload: Any) -> Optional[str]:
    """Extract target LLM provider route from session/selectModel or session/prompt payloads."""
    if not isinstance(payload, dict):
        return None
    target = payload.get("payload", {}).get("args", payload) if isinstance(payload.get("payload"), dict) else payload
    if isinstance(target, dict):
        req_obj = target.get("request") if isinstance(target.get("request"), dict) else target
        if isinstance(req_obj, dict):
            prov = req_obj.get("provider")
            if isinstance(prov, str) and prov.strip():
                return prov.strip()
    return None


def filter_provider_catalog_payload(
    method_norm: str, resp_json: Any, user_id: Any
) -> tuple[Any, bool]:
    """Filter modelCatalog, listProviders, and settings/describe to public + user-owned providers."""
    if not isinstance(resp_json, dict) or not isinstance(resp_json.get("result"), dict):
        return resp_json, False
    val = resp_json["result"].get("value")
    modified = False

    if method_norm == "session/modelCatalog" and isinstance(val, dict) and isinstance(val.get("groups"), list):
        filtered = [
            g for g in val["groups"]
            if isinstance(g, dict) and is_provider_allowed_for_user(g.get("id"), user_id)
        ]
        if len(filtered) != len(val["groups"]):
            val["groups"] = filtered
            modified = True
    elif method_norm == "llm/listProviders" and isinstance(val, list):
        filtered = [
            p for p in val
            if isinstance(p, dict) and is_provider_allowed_for_user(p.get("provider") or p.get("id"), user_id)
        ]
        if len(filtered) != len(val):
            resp_json["result"]["value"] = filtered
            modified = True
    elif method_norm == "settings/describe" and isinstance(val, dict) and isinstance(val.get("namespaces"), list):
        for ns_item in val["namespaces"]:
            if not isinstance(ns_item, dict) or ns_item.get("ns") != "llm-pi-ai":
                continue
            ns_val = ns_item.get("value")
            if isinstance(ns_val, dict) and isinstance(ns_val.get("providers"), dict):
                kept = {
                    k: v for k, v in ns_val["providers"].items()
                    if is_provider_allowed_for_user(k, user_id)
                }
                if len(kept) != len(ns_val["providers"]):
                    ns_val["providers"] = kept
                    modified = True

    return resp_json, modified
