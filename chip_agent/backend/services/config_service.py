# -*- coding: utf-8 -*-
"""
config_service.py — 后端隔离层：把 gui/ 的配置/记忆/技能/工具暴露给 FastAPI。

提供只读配置视图（敏感字段打码）和主配置保存。
不直接暴露内部路径；技能列表、工具元数据从 gui 模块读取。
"""
import os
import sys
import json
import logging
import copy
import tempfile
import threading

from runtime_config import DATA_DIR

logger = logging.getLogger(__name__)

# ── 项目路径（兼容 PyInstaller 冻结环境）──────────────────────────────
if getattr(sys, 'frozen', False):
    # PyInstaller: sys._MEIPASS 指向临时解压目录
    if sys._MEIPASS not in sys.path:
        sys.path.insert(0, sys._MEIPASS)
    _PROJECT_ROOT = sys._MEIPASS
else:
    _PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if _PROJECT_ROOT not in sys.path:
        sys.path.insert(0, _PROJECT_ROOT)
_GUI_DIR = str(DATA_DIR)
_config_lock = threading.RLock()

# 缓存
_config_cache = None
_ftp_cache = None
_memory_cache = None
_tool_meta_cache = None
_skills_cache = None


def _atomic_write_json(path: str, value) -> None:
    """Durably replace JSON without exposing a partially written file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".chipagent-", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _masked(value) -> bool:
    return isinstance(value, str) and "***" in value


def _preserve_masked_secrets(current: dict, updates: dict) -> dict:
    clean = copy.deepcopy(updates)
    for key in ("api_key", "password"):
        if _masked(clean.get(key)):
            clean[key] = current.get(key, "")
    if isinstance(clean.get("vision_api"), dict) and _masked(clean["vision_api"].get("key")):
        clean["vision_api"]["key"] = (current.get("vision_api") or {}).get("key", "")
    if isinstance(clean.get("external_apis"), list):
        previous = current.get("external_apis") or []
        for index, item in enumerate(clean["external_apis"]):
            if isinstance(item, dict) and _masked(item.get("key")):
                item["key"] = previous[index].get("key", "") if index < len(previous) else ""
    return clean


def _mask_secret(value: str, keep: int = 4) -> str:
    """打码敏感字段：保留前 keep 位，其余用 *** 代替。"""
    if not value:
        return ''
    if len(value) <= keep:
        return '***'
    return value[:keep] + '***'


def get_config() -> dict:
    """读取 gui/config.json（带缓存）。"""
    global _config_cache
    if _config_cache is None:
        cfg_path = os.path.join(_GUI_DIR, "config.json")
        try:
            with open(cfg_path, encoding="utf-8") as f:
                _config_cache = json.load(f)
        except Exception:
            # config.json 不存在（首次运行/新部署）：若存在模板则用模板作为默认配置
            _config_cache = {}
            tpl_path = os.path.join(_GUI_DIR, "config.template.json")
            try:
                with open(tpl_path, encoding="utf-8") as f:
                    _config_cache = json.load(f)
            except Exception:
                pass
    return copy.deepcopy(_config_cache)


def get_config_safe() -> dict:
    """返回打码后的配置视图（api_key / password 等敏感字段打码）。"""
    cfg = get_config()
    view = dict(cfg)
    # 主 API key 打码
    if 'api_key' in view:
        view['api_key'] = _mask_secret(str(view['api_key']))
    # TMS 密码打码
    if 'password' in view:
        view['password'] = _mask_secret(str(view['password']), keep=0)
    # external_apis 里每个 key 打码
    if 'external_apis' in view:
        view['external_apis'] = [
            {**api, 'key': _mask_secret(str(api.get('key', '')))}
            for api in view['external_apis']
        ]
    if isinstance(view.get('providers_catalog'), list):
        view['providers_catalog'] = [
            {**p, 'api_key': _mask_secret(str(p.get('api_key', '')))} if isinstance(p, dict) else p
            for p in view['providers_catalog']
        ]
    # vision_api key 打码
    if isinstance(view.get('vision_api'), dict):
        view['vision_api'] = {
            **view['vision_api'],
            'key': _mask_secret(str(view['vision_api'].get('key', ''))),
        }
    # 沙盒状态（供前端渲染切换控件）
    try:
        view['sandbox_status'] = _sandbox_status_api(cfg, None)
    except Exception:
        pass
    # 把 agent.compress_threshold 提到顶层方便前端读取
    try:
        _agent = cfg.get('agent', {}) or {}
        view['compress_threshold'] = _agent.get('compress_threshold', 1.0)
    except Exception:
        view['compress_threshold'] = 1.0
    # model_params 透传（top_p / max_tokens / frequency_penalty / presence_penalty / seed）
    view['model_params'] = cfg.get('model_params') or {}
    return view


def _sandbox_status_api(cfg, api_target=None):
    """按指定 API 计算沙盒状态。api_target=None 用主 API。

    返回 dict：enabled / is_trusted_ai / can_switch / mode / default_mode / reason / sandbox_dir
    """
    try:
        from services.agent.sandbox import resolve_sandbox, is_trusted_ai
        # select_api 原在 core.py（旧 Agent 主循环，已删除），迁至 api_select.py
        from services.agent.api_select import select_api
        sbx = (cfg or {}).get('sandbox', {}) or {}
        # 确定该 API 的 api_url（跨API切换时用所选 API）
        _u, _k, _m, _ext = select_api(cfg, api_target)
        api_url = _u
        trusted = is_trusted_ai(str(api_url), sbx.get('trusted_ai_hosts', []) or [])
        # 临时替换 api_url 以正确判定沙盒
        tmp_cfg = dict(cfg or {})
        tmp_cfg['api_url'] = api_url
        _sb, mode, reason = resolve_sandbox(tmp_cfg, None)
        default_mode = sbx.get('default_mode', 'any_access') if sbx.get('enabled', True) else 'any_access'
        return {
            'enabled': bool(sbx.get('enabled', True)),
            'is_trusted_ai': trusted,
            'can_switch': trusted,          # 仅公司环境可切换
            'mode': mode,                    # 当前生效模式
            'default_mode': default_mode,
            'reason': reason,
            'sandbox_dir': sbx.get('sandbox_dir', ''),
        }
    except Exception:
        return None


def save_config(updates: dict) -> dict:
    """合并更新写回 gui/config.json，返回打码后的最新视图。

    注意：不覆盖 tools_enabled（工具启用状态由专门接口管理），
    避免前端误清。
    """
    global _config_cache
    cfg = get_config()
    updates = _preserve_masked_secrets(cfg, updates)
    # 合并，但保护 tools_enabled 不被覆盖
    tools_enabled = cfg.get('tools_enabled')
    cfg.update(updates)
    if tools_enabled is not None and 'tools_enabled' not in updates:
        cfg['tools_enabled'] = tools_enabled
    cfg_path = os.path.join(_GUI_DIR, "config.json")
    try:
        _atomic_write_json(cfg_path, cfg)
        _config_cache = copy.deepcopy(cfg)
        # 同步清除 agent_service 的 config 缓存，防止改了 key 但对话还在用旧缓存
        try:
            from services import agent_service
            agent_service._config_cache = None
        except Exception:
            pass
    except Exception as e:
        logger.error(f"save_config 写入失败: {e}")
        return {"error": f"配置保存失败：{e}", **get_config_safe()}
    return get_config_safe()


def get_ftp_config() -> list:
    """读取 gui/ftp_config.json（pwd 打码）。"""
    global _ftp_cache
    if _ftp_cache is None:
        ftp_path = os.path.join(_GUI_DIR, "ftp_config.json")
        try:
            with open(ftp_path, encoding="utf-8") as f:
                data = json.load(f)
            _ftp_cache = [
                {**srv, 'pwd': _mask_secret(str(srv.get('pwd', '')), keep=0)}
                for srv in (data or [])
            ]
        except Exception:
            _ftp_cache = []
    return _ftp_cache


def get_memory() -> dict:
    """读取 gui/agent_memory.json（记忆文件）。"""
    global _memory_cache
    if _memory_cache is None:
        mem_path = os.path.join(_GUI_DIR, "agent_memory.json")
        default = {
            "user_prefs": {},
            "frequent_chips": {},
            "history": [],
            "notes": [],
            "project_prefs": {},
            "frequent_docs": {},
            "conversation_summaries": {},
        }
        try:
            with open(mem_path, encoding="utf-8") as f:
                data = json.load(f)
            _memory_cache = {**default, **data}
        except Exception:
            _memory_cache = dict(default)
    return _memory_cache


def clear_history() -> dict:
    """清空记忆中的 history 列表。"""
    global _memory_cache
    mem = get_memory()
    mem['history'] = []
    mem_path = os.path.join(_GUI_DIR, "agent_memory.json")
    try:
        _atomic_write_json(mem_path, mem)
        _memory_cache = copy.deepcopy(mem)
    except Exception:
        logger.exception("clear_history failed")
        raise
    return mem


def get_tool_meta() -> list:
    """读取 MCP 工具目录（services/tools_catalog.py，与 mcp_server 实际工具对应），
    返回 [{name, label, category, desc}]。"""
    global _tool_meta_cache
    if _tool_meta_cache is None:
        try:
            from services.tools_catalog import TOOLS_CATALOG
            _tool_meta_cache = [
                {'name': k, 'label': v[0], 'category': v[1], 'desc': v[2]}
                for k, v in TOOLS_CATALOG.items()
            ]
        except Exception as e:
            import logging
            logging.warning(f"get_tool_meta 导入失败: {e}")
            _tool_meta_cache = []
    return _tool_meta_cache


def get_tools() -> list:
    """工具列表 + 启用状态（来自 config.tools_enabled）。"""
    meta = get_tool_meta()
    cfg = get_config()
    enabled = cfg.get('tools_enabled') or {}
    return [{**m, 'enabled': enabled.get(m['name'], True)} for m in meta]


def save_tools_enabled(enabled_map: dict) -> list:
    """保存工具启用状态到 config.tools_enabled。"""
    global _config_cache
    cfg = get_config()
    cfg['tools_enabled'] = enabled_map
    cfg_path = os.path.join(_GUI_DIR, "config.json")
    try:
        _atomic_write_json(cfg_path, cfg)
        _config_cache = copy.deepcopy(cfg)
    except Exception:
        logger.exception("save_tools_enabled failed")
        raise
    return get_tools()


def get_skills() -> list:
    """列出 gui/skills/*.md 技能（名 + 一句话描述）。"""
    global _skills_cache
    if _skills_cache is None:
        skills_dir = os.path.join(_GUI_DIR, "skills")
        result = []
        try:
            for fname in sorted(os.listdir(skills_dir)):
                if not fname.endswith('.md') or fname.startswith('_'):
                    continue
                name = fname[:-3]
                desc = _extract_desc(os.path.join(skills_dir, fname))
                result.append({'name': name, 'desc': desc})
        except Exception:
            pass
        _skills_cache = result
    return _skills_cache


def _extract_desc(path: str) -> str:
    """从技能 .md 文件首段提取一句话描述。"""
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                # 取第一个非空非标题行，截断
                return line[:60]
    except Exception:
        pass
    return ''


_PROXY_FALLBACK_STATUSES = {400, 502, 503, 504}
_RESOLVE_URL_CACHE: dict[str, tuple[float, str]] = {}
_RESOLVE_URL_TTL_SECONDS = 300.0


def _resolve_private_ip_url(target_url):
    """Resolve an HTTP intranet hostname to a private IPv4 URL to bypass transparent proxies."""
    import ipaddress
    import socket
    import urllib.parse

    parsed = urllib.parse.urlparse(target_url)
    host = parsed.hostname
    if parsed.scheme != "http" or not host:
        return None
    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:
        pass

    try:
        addr_info = socket.getaddrinfo(host, None, socket.AF_INET)
    except Exception:
        return None

    resolved_ip = None
    for entry in addr_info:
        candidate = entry[4][0]
        try:
            if ipaddress.ip_address(candidate).is_private:
                resolved_ip = candidate
                break
        except ValueError:
            continue
    if not resolved_ip:
        return None

    netloc = f"{resolved_ip}:{parsed.port}" if parsed.port else resolved_ip
    return urllib.parse.urlunparse(parsed._replace(netloc=netloc))


def _probe_http_endpoint(url, headers, timeout=15.0):
    """Send a GET probe bypassing environment proxy settings and return (status, body, content_type, error)."""
    try:
        import httpx
    except Exception:
        httpx = None

    if httpx is not None:
        try:
            with httpx.Client(timeout=timeout, trust_env=False) as client:
                resp = client.get(url, headers=headers)
            return resp.status_code, resp.content, resp.headers.get("content-type", ""), None
        except Exception as exc:
            return None, b"", "", str(exc)

    import urllib.error
    import urllib.request

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type", "") if resp.headers else ""
            return resp.status, resp.read(), ctype, None
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read()
        except Exception:
            body = b""
        ctype = exc.headers.get("Content-Type", "") if exc.headers else ""
        return exc.code, body, ctype, str(exc)
    except Exception as exc:
        return None, b"", "", str(exc)


def _needs_proxy_fallback(status_code, body_bytes, content_type):
    """Return True when an HTTP probe likely hit a transparent proxy failure."""
    if status_code is None or status_code in _PROXY_FALLBACK_STATUSES:
        return True
    ctype = (content_type or "").lower()
    preview = (body_bytes or b"")[:512].lower()
    return "text/html" in ctype or b"<html" in preview


def resolve_reachable_api_url(api_url, api_key=""):
    """Return a reachable base URL, falling back to private IPv4 when transparent proxies block domain HTTP."""
    import ipaddress
    import time
    import urllib.parse

    clean_url = (api_url or "").strip().rstrip("/")
    if not clean_url:
        return clean_url

    parsed = urllib.parse.urlparse(clean_url)
    host = (parsed.hostname or "").strip()
    if parsed.scheme != "http" or not host:
        return clean_url
    try:
        ipaddress.ip_address(host)
        return clean_url
    except ValueError:
        pass
    # Single-label Docker service hostnames (e.g., antigravity-manager) resolve internally without proxy probes.
    if "." not in host:
        return clean_url

    cache_key = f"{clean_url}|{hash(api_key or '')}"
    now = time.time()
    cached = _RESOLVE_URL_CACHE.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]

    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    status_code, body_bytes, ctype, _ = _probe_http_endpoint(f"{clean_url}/models", headers, timeout=1.5)
    resolved = clean_url
    if _needs_proxy_fallback(status_code, body_bytes, ctype):
        direct_url = _resolve_private_ip_url(clean_url)
        if direct_url:
            direct_status, direct_body, direct_ctype, _ = _probe_http_endpoint(
                f"{direct_url}/models", headers, timeout=1.5
            )
            if not _needs_proxy_fallback(direct_status, direct_body, direct_ctype):
                logger.info("Bypassed transparent HTTP proxy for LLM API: %s -> %s", clean_url, direct_url)
                resolved = direct_url

    _RESOLVE_URL_CACHE[cache_key] = (now + _RESOLVE_URL_TTL_SECONDS, resolved)
    return resolved


def test_connection(api_url, api_key):
    """Test OpenAI-compatible API connectivity and fetch available models.

    Returns {ok, models, model_ids, latency, error}.
    """
    import time

    if not api_url:
        return {"ok": False, "error": "API URL is empty"}

    t0 = time.time()
    clean_url = api_url.rstrip("/")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    status_code, body_bytes, ctype, err = _probe_http_endpoint(f"{clean_url}/models", headers, timeout=15.0)
    if _needs_proxy_fallback(status_code, body_bytes, ctype):
        direct_base = _resolve_private_ip_url(clean_url)
        if direct_base:
            d_status, d_body, d_ctype, d_err = _probe_http_endpoint(f"{direct_base}/models", headers, timeout=15.0)
            if not _needs_proxy_fallback(d_status, d_body, d_ctype):
                logger.info("Using direct private IP fallback for connection test: %s -> %s", clean_url, direct_base)
                status_code, body_bytes, ctype, err = d_status, d_body, d_ctype, d_err

    latency = round(time.time() - t0, 2)
    if status_code is None:
        return {"ok": False, "error": err or "Connection failed", "latency": latency}
    if status_code != 200:
        return {"ok": False, "error": f"HTTP {status_code}", "latency": latency}
    try:
        data = json.loads(body_bytes.decode("utf-8"))
        models = data.get("data", []) or []
        ids = [m.get("id") for m in models if isinstance(m, dict)]
        return {"ok": True, "models": models[:50], "model_ids": ids, "latency": latency}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "latency": latency}
