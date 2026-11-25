import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.models.ai_config import AiProviderConfig
from app.models.vpn_config import AntiVpnSetting, VpnNode

SINGBOX_CONFIG_DIR = os.environ.get("SINGBOX_CONFIG_DIR", "/app/singbox_config")
SINGBOX_PROXY_URL = os.environ.get("SINGBOX_PROXY_URL", "http://sing-box:7890")
SINGBOX_API_URL = os.environ.get("SINGBOX_API_URL", "http://sing-box:9090")
ANTIGRAVITY_INTERNAL_URL = os.environ.get("ANTIGRAVITY_INTERNAL_URL", "http://antigravity-manager:8045")
ANTIGRAVITY_API_KEY = os.environ.get("ANTIGRAVITY_API_KEY", "")
ANTIGRAVITY_WEB_PASSWORD = os.environ.get("ANTIGRAVITY_WEB_PASSWORD", "admin123456")
ANTIGRAVITY_PORT = int(os.environ.get("ANTIGRAVITY_PORT", "8046") or 8046)

SKIP_OUTBOUND_TYPES = {"direct", "block", "dns", "selector", "urltest", "freedom", "blackhole", "loopback"}
PROTOCOL_ALIASES = {
    "ss": "shadowsocks",
    "ssr": "shadowsocksr",
    "hy2": "hysteria2",
    "hy": "hysteria",
    "socks5": "socks",
    "socks4": "socks",
}
PROXY_OUTBOUND_TYPES = {
    "vless",
    "vmess",
    "trojan",
    "shadowsocks",
    "shadowsocksr",
    "hysteria",
    "hysteria2",
    "tuic",
    "socks",
    "http",
    "wireguard",
    "ssh",
    "shadowtls",
    "anytls",
    "tor",
}

DEFAULT_ANTIGRAVITY_MODELS = [
    {"id": "claude-sonnet-4-5", "contextWindow": 200000, "maxTokens": 16000, "reasoning": True},
    {"id": "gemini-2.5-pro", "contextWindow": 1000000, "maxTokens": 32000, "reasoning": True},
    {"id": "gemini-2.5-flash", "contextWindow": 1000000, "maxTokens": 16000, "reasoning": True},
]


def ensure_anti_vpn_setting(db: Session) -> AntiVpnSetting:
    """Return the singleton AntiVpnSetting row, creating it if absent."""
    row = db.query(AntiVpnSetting).first()
    if not row:
        row = AntiVpnSetting(
            enabled=False,
            active_node_id=None,
            antigravity_url=ANTIGRAVITY_INTERNAL_URL,
            singbox_proxy_url=SINGBOX_PROXY_URL,
            singbox_api_url=SINGBOX_API_URL,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def _strip_jsonc_comments(text: str) -> str:
    """Remove // and /* */ comments outside JSON string literals."""
    pattern = re.compile(r'("(?:\\.|[^"\\])*")|//[^\r\n]*|/\*[\s\S]*?\*/')
    return pattern.sub(lambda m: m.group(1) if m.group(1) else "", text)


def _sanitize_outbound(item: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize a single sing-box proxy outbound object for standalone container routing."""
    cleaned = json.loads(json.dumps(item))
    if isinstance(cleaned.get("domain_resolver"), str) and cleaned["domain_resolver"] != "local":
        cleaned["domain_resolver"] = "local"
    if "detour" in cleaned and not cleaned["detour"]:
        cleaned.pop("detour", None)
    return cleaned


def _convert_xray_stream_settings(stream: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Convert Xray/V2Ray streamSettings into sing-box tls and transport objects."""
    if not isinstance(stream, dict):
        return None, None

    security = str(stream.get("security") or "").strip().lower()
    tls_obj: Optional[Dict[str, Any]] = None

    if security == "tls":
        tls_s = stream.get("tlsSettings") if isinstance(stream.get("tlsSettings"), dict) else {}
        tls_obj = {"enabled": True}
        sni = tls_s.get("serverName") or stream.get("sni")
        if sni:
            tls_obj["server_name"] = str(sni)
        if tls_s.get("allowInsecure"):
            tls_obj["insecure"] = True
        if isinstance(tls_s.get("alpn"), list) and tls_s["alpn"]:
            tls_obj["alpn"] = tls_s["alpn"]
        fp = tls_s.get("fingerprint")
        if fp:
            tls_obj["utls"] = {"enabled": True, "fingerprint": str(fp)}
    elif security == "reality":
        r_s = stream.get("realitySettings") if isinstance(stream.get("realitySettings"), dict) else {}
        pub_key = str(r_s.get("publicKey") or r_s.get("password") or "")
        reality_cfg: Dict[str, Any] = {"enabled": True, "public_key": pub_key}
        if r_s.get("shortId") is not None:
            reality_cfg["short_id"] = str(r_s["shortId"])
        tls_obj = {
            "enabled": True,
            "reality": reality_cfg,
            "utls": {"enabled": True, "fingerprint": str(r_s.get("fingerprint") or "chrome")},
        }
        if r_s.get("serverName"):
            tls_obj["server_name"] = str(r_s["serverName"])

    network = str(stream.get("network") or "tcp").strip().lower()
    transport_obj: Optional[Dict[str, Any]] = None
    if network == "ws":
        ws_s = stream.get("wsSettings") if isinstance(stream.get("wsSettings"), dict) else {}
        transport_obj = {"type": "ws", "path": ws_s.get("path") or "/"}
        headers = dict(ws_s.get("headers") or {}) if isinstance(ws_s.get("headers"), dict) else {}
        if ws_s.get("host") and "Host" not in headers:
            headers["Host"] = ws_s["host"]
        if headers:
            transport_obj["headers"] = headers
    elif network == "grpc":
        grpc_s = stream.get("grpcSettings") if isinstance(stream.get("grpcSettings"), dict) else {}
        transport_obj = {"type": "grpc", "service_name": grpc_s.get("serviceName") or ""}
    elif network in ("http", "h2"):
        http_s = stream.get("httpSettings") if isinstance(stream.get("httpSettings"), dict) else {}
        transport_obj = {"type": "http", "path": http_s.get("path") or "/"}
        if isinstance(http_s.get("host"), list) and http_s["host"]:
            transport_obj["host"] = http_s["host"]
    elif network == "httpupgrade":
        hu_s = stream.get("httpupgradeSettings") if isinstance(stream.get("httpupgradeSettings"), dict) else {}
        transport_obj = {"type": "httpupgrade", "path": hu_s.get("path") or "/"}
        if hu_s.get("host"):
            transport_obj["host"] = str(hu_s["host"])

    return tls_obj, transport_obj


def _convert_xray_outbound(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Convert an Xray/V2Ray JSON outbound (protocol + settings) into a sing-box outbound."""
    raw_proto = str(item.get("protocol") or "").strip().lower()
    proto = PROTOCOL_ALIASES.get(raw_proto, raw_proto)
    if not proto or proto in SKIP_OUTBOUND_TYPES or proto not in PROXY_OUTBOUND_TYPES:
        return None

    settings = item.get("settings") if isinstance(item.get("settings"), dict) else {}
    stream = item.get("streamSettings") if isinstance(item.get("streamSettings"), dict) else {}
    tls_obj, transport_obj = _convert_xray_stream_settings(stream)

    out: Dict[str, Any] = {"type": proto}
    if item.get("tag"):
        out["tag"] = str(item["tag"])

    if proto in ("vless", "vmess"):
        vnext = settings.get("vnext")
        if not isinstance(vnext, list) or not vnext or not isinstance(vnext[0], dict):
            return None
        srv = vnext[0]
        users = srv.get("users") if isinstance(srv.get("users"), list) else []
        user = users[0] if users and isinstance(users[0], dict) else {}
        out["server"] = srv.get("address")
        out["server_port"] = srv.get("port")
        out["uuid"] = user.get("id")
        if proto == "vless" and user.get("flow"):
            out["flow"] = user["flow"]
        if proto == "vmess":
            out["alter_id"] = int(user.get("alterId") or 0)
            out["security"] = user.get("security") or "auto"
    elif proto in ("trojan", "shadowsocks", "socks", "http"):
        servers = settings.get("servers")
        if not isinstance(servers, list) or not servers or not isinstance(servers[0], dict):
            return None
        srv = servers[0]
        out["server"] = srv.get("address")
        out["server_port"] = srv.get("port")
        if proto == "trojan":
            out["password"] = srv.get("password")
        elif proto == "shadowsocks":
            out["method"] = srv.get("method")
            out["password"] = srv.get("password")
        else:
            users = srv.get("users") if isinstance(srv.get("users"), list) else []
            if users and isinstance(users[0], dict):
                if users[0].get("user"):
                    out["username"] = users[0]["user"]
                if users[0].get("pass"):
                    out["password"] = users[0]["pass"]
    else:
        return None

    if not out.get("server") or not out.get("server_port"):
        return None
    if tls_obj:
        out["tls"] = tls_obj
    if transport_obj:
        out["transport"] = transport_obj
    return out


def _convert_clash_proxy(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Convert a Clash-style proxy dictionary (server + port) into a sing-box outbound."""
    raw_type = str(item.get("type") or "").strip().lower()
    ptype = PROTOCOL_ALIASES.get(raw_type, raw_type)
    if not ptype or ptype in SKIP_OUTBOUND_TYPES or ptype not in PROXY_OUTBOUND_TYPES:
        return None

    server = item.get("server")
    port = item.get("port")
    if not server or not port:
        return None

    out: Dict[str, Any] = {
        "type": ptype,
        "tag": str(item.get("name") or item.get("tag") or f"{ptype}-{server}"),
        "server": str(server),
        "server_port": int(port),
    }

    if ptype in ("vless", "vmess") and item.get("uuid"):
        out["uuid"] = item["uuid"]
        if ptype == "vless" and item.get("flow"):
            out["flow"] = item["flow"]
        if ptype == "vmess":
            out["alter_id"] = int(item.get("alterId") or 0)
            out["security"] = item.get("cipher") or "auto"
    elif ptype == "trojan" and item.get("password"):
        out["password"] = item["password"]
    elif ptype == "shadowsocks":
        out["method"] = item.get("cipher") or item.get("method")
        out["password"] = item.get("password")
    elif ptype == "hysteria2":
        out["password"] = item.get("password")
    elif ptype in ("socks", "http"):
        if item.get("username"):
            out["username"] = item["username"]
        if item.get("password"):
            out["password"] = item["password"]

    if item.get("tls") or item.get("reality-opts") or ptype in ("trojan", "hysteria2"):
        tls_cfg: Dict[str, Any] = {"enabled": True}
        sni = item.get("servername") or item.get("sni")
        if sni:
            tls_cfg["server_name"] = str(sni)
        if item.get("skip-cert-verify"):
            tls_cfg["insecure"] = True
        if isinstance(item.get("alpn"), list) and item["alpn"]:
            tls_cfg["alpn"] = item["alpn"]
        if item.get("client-fingerprint"):
            tls_cfg["utls"] = {"enabled": True, "fingerprint": str(item["client-fingerprint"])}
        if isinstance(item.get("reality-opts"), dict):
            r_opts = item["reality-opts"]
            tls_cfg["reality"] = {
                "enabled": True,
                "public_key": str(r_opts.get("public-key") or ""),
                "short_id": str(r_opts.get("short-id") or ""),
            }
        out["tls"] = tls_cfg

    net_type = str(item.get("network") or "").strip().lower()
    if net_type == "ws":
        ws_opts = item.get("ws-opts") if isinstance(item.get("ws-opts"), dict) else {}
        tr: Dict[str, Any] = {"type": "ws", "path": ws_opts.get("path") or "/"}
        if isinstance(ws_opts.get("headers"), dict) and ws_opts["headers"]:
            tr["headers"] = ws_opts["headers"]
        out["transport"] = tr
    elif net_type == "grpc":
        grpc_opts = item.get("grpc-opts") if isinstance(item.get("grpc-opts"), dict) else {}
        out["transport"] = {"type": "grpc", "service_name": grpc_opts.get("grpc-service-name") or ""}

    return out


def _convert_wireguard_endpoint(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Convert a sing-box 1.11+ wireguard endpoint entry into a sing-box wireguard outbound."""
    peers = item.get("peers")
    if not isinstance(peers, list) or not peers or not isinstance(peers[0], dict):
        return None
    peer = peers[0]
    if not peer.get("address") or not peer.get("port"):
        return None
    out: Dict[str, Any] = {
        "type": "wireguard",
        "tag": str(item.get("tag") or f"wireguard-{peer['address']}"),
        "server": str(peer["address"]),
        "server_port": int(peer["port"]),
        "local_address": item.get("address") or item.get("local_address") or [],
        "private_key": item.get("private_key") or "",
        "peer_public_key": peer.get("public_key") or "",
    }
    if peer.get("pre_shared_key"):
        out["pre_shared_key"] = peer["pre_shared_key"]
    if peer.get("reserved"):
        out["reserved"] = peer["reserved"]
    if item.get("mtu"):
        out["mtu"] = item["mtu"]
    return out


def _extract_candidate_lists(parsed: Any) -> Tuple[List[Any], List[str]]:
    """Collect candidate node dictionaries from sing-box, Xray, or Clash JSON structures."""
    if isinstance(parsed, list):
        return parsed, ["array"]
    if not isinstance(parsed, dict):
        raise ValueError(
            "Unsupported JSON structure: provide a sing-box config with 'outbounds', a single outbound object, or an outbound array"
        )

    top_keys = list(parsed.keys())
    candidates: List[Any] = []
    if isinstance(parsed.get("outbounds"), list):
        candidates.extend(parsed["outbounds"])
    if isinstance(parsed.get("endpoints"), list):
        candidates.extend(parsed["endpoints"])
    if isinstance(parsed.get("proxies"), list):
        candidates.extend(parsed["proxies"])
    if isinstance(parsed.get("outbound"), dict):
        candidates.append(parsed["outbound"])
    if not candidates and ("type" in parsed or "protocol" in parsed):
        candidates.append(parsed)

    if not candidates:
        raise ValueError(
            f"Unsupported JSON structure (top-level keys: {top_keys[:10]}): expected 'outbounds', 'proxies', 'endpoints', or a node object"
        )
    return candidates, top_keys


def parse_singbox_nodes(raw_content: str) -> List[Dict[str, Any]]:
    """Parse proxy outbound nodes from sing-box, Xray/V2Ray, or Clash JSON inputs."""
    text = (raw_content or "").lstrip("\ufeff").strip()
    if not text:
        raise ValueError("Imported JSON content is empty")

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        try:
            parsed = json.loads(_strip_jsonc_comments(text))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON syntax: {exc.msg} (line {exc.lineno}, col {exc.colno})")

    candidates, top_keys = _extract_candidate_lists(parsed)
    skipped_types: List[str] = []
    nodes: List[Dict[str, Any]] = []

    for idx, item in enumerate(candidates):
        if not isinstance(item, dict):
            continue

        normalized_item: Optional[Dict[str, Any]] = None
        if "protocol" in item and "type" not in item:
            raw_proto = str(item.get("protocol") or "").strip().lower()
            normalized_item = _convert_xray_outbound(item)
            if normalized_item is None and raw_proto:
                skipped_types.append(raw_proto)
        else:
            raw_type = str(item.get("type") or "").strip().lower()
            ptype = PROTOCOL_ALIASES.get(raw_type, raw_type)
            if not ptype or ptype in SKIP_OUTBOUND_TYPES:
                if ptype:
                    skipped_types.append(ptype)
                continue
            if ptype == "wireguard" and "peers" in item and "server" not in item:
                normalized_item = _convert_wireguard_endpoint(item)
            elif "port" in item and "server_port" not in item and "server" in item:
                normalized_item = _convert_clash_proxy(item)
            elif ptype in PROXY_OUTBOUND_TYPES or "server" in item:
                normalized_item = _sanitize_outbound(item)
                normalized_item["type"] = ptype
            else:
                skipped_types.append(ptype)

        if not normalized_item:
            continue

        ptype = str(normalized_item.get("type") or "").strip().lower()
        server = str(normalized_item.get("server") or "").strip() or None
        raw_port = normalized_item.get("server_port")
        try:
            server_port = int(raw_port) if raw_port is not None else None
        except (TypeError, ValueError):
            server_port = None

        tag = str(normalized_item.get("tag") or "").strip()
        if not tag:
            tag = f"{ptype}-{server or idx + 1}"
            if server_port:
                tag = f"{tag}:{server_port}"
        normalized_item["tag"] = tag

        nodes.append(
            {
                "tag": tag[:128],
                "protocol_type": ptype[:64],
                "server": server[:256] if server else None,
                "server_port": server_port,
                "outbound": normalized_item,
            }
        )

    if not nodes:
        unique_skipped = sorted(set(skipped_types))
        raise ValueError(
            f"No valid proxy outbound nodes found in JSON (top-level keys: {top_keys[:8]}, skipped types: {unique_skipped[:10]})"
        )
    return nodes


def build_singbox_config(enabled: bool, active_node: Optional[VpnNode]) -> Dict[str, Any]:
    """Build the controlled sing-box 1.14+ runtime config preserving mixed inbound and clash_api."""
    outbounds: List[Dict[str, Any]] = []
    final_outbound = "direct"

    if enabled and active_node is not None:
        node_outbound = json.loads(active_node.outbound_json)
        node_outbound["tag"] = "proxy-node"
        outbounds.append(node_outbound)
        final_outbound = "proxy-node"

    outbounds.append({"type": "direct", "tag": "direct"})

    return {
        "log": {
            "level": "info",
            "timestamp": True,
        },
        "dns": {
            "servers": [
                {
                    "type": "local",
                    "tag": "local",
                }
            ]
        },
        "experimental": {
            "clash_api": {
                "external_controller": "0.0.0.0:9090",
                "default_mode": "rule",
            }
        },
        "inbounds": [
            {
                "type": "mixed",
                "tag": "mixed-in",
                "listen": "0.0.0.0",
                "listen_port": 7890,
            }
        ],
        "outbounds": outbounds,
        "route": {
            "default_domain_resolver": "local",
            "final": final_outbound,
        },
    }


def _atomic_write_text(path: str, content: str) -> None:
    """Atomically write text file using a temp file and os.replace."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = f"{path}.tmp.{os.getpid()}"
    with open(tmp_path, "w", encoding="utf-8") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, path)


def _read_supervisor_status(status_path: str) -> Optional[Dict[str, Any]]:
    """Read sing-box supervisor status file if present."""
    try:
        if os.path.exists(status_path):
            with open(status_path, "r", encoding="utf-8") as handle:
                return json.load(handle)
    except Exception:
        pass
    return None


def apply_singbox_config(enabled: bool, active_node: Optional[VpnNode]) -> Tuple[bool, Optional[str]]:
    """Write sing-box runtime config, trigger supervisor reload, and verify validation result."""
    config_path = os.path.join(SINGBOX_CONFIG_DIR, "config.json")
    state_dir = os.path.join(SINGBOX_CONFIG_DIR, ".state")
    reload_flag = os.path.join(state_dir, "reload.flag")
    status_path = os.path.join(state_dir, "status.json")

    previous_config: Optional[str] = None
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as handle:
                previous_config = handle.read()
        except Exception:
            previous_config = None

    prev_status_mtime = os.path.getmtime(status_path) if os.path.exists(status_path) else 0.0
    new_cfg = build_singbox_config(enabled=enabled, active_node=active_node)
    _atomic_write_text(config_path, json.dumps(new_cfg, ensure_ascii=False, indent=2) + "\n")
    _atomic_write_text(reload_flag, str(time.time()))

    deadline = time.time() + 6.0
    while time.time() < deadline:
        if os.path.exists(status_path):
            cur_mtime = os.path.getmtime(status_path)
            if cur_mtime > prev_status_mtime:
                status_obj = _read_supervisor_status(status_path)
                if status_obj is not None:
                    if status_obj.get("ok") is True:
                        return True, None
                    err_msg = str(status_obj.get("error") or "sing-box config validation failed")
                    if previous_config is not None:
                        _atomic_write_text(config_path, previous_config)
                        _atomic_write_text(reload_flag, str(time.time()))
                    return False, err_msg
        time.sleep(0.25)

    return True, "Configuration written; waiting for sing-box container supervisor acknowledgement"


def sync_antigravity_provider(db: Session, setting: AntiVpnSetting) -> None:
    """Enable or disable the shared Antigravity LLM provider in ai_provider_configs."""
    row = (
        db.query(AiProviderConfig)
        .filter(AiProviderConfig.user_id.is_(None), AiProviderConfig.provider_key == "antigravity")
        .first()
    )
    base_url = f"{setting.antigravity_url.rstrip('/')}/v1"
    if row:
        row.enabled = bool(setting.enabled)
        if row.display_name == "Antigravity Manager":
            row.display_name = "Antigravity"
        row.base_url = base_url
        if not row.api_key and ANTIGRAVITY_API_KEY:
            row.api_key = ANTIGRAVITY_API_KEY
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
    elif setting.enabled:
        row = AiProviderConfig(
            user_id=None,
            provider_key="antigravity",
            display_name="Antigravity",
            base_url=base_url,
            api_key=ANTIGRAVITY_API_KEY,
            models_json=json.dumps(DEFAULT_ANTIGRAVITY_MODELS),
            is_default=False,
            enabled=True,
        )
        db.add(row)
        db.commit()

    try:
        from app.api.routes.ai_config import sync_all_providers_to_chipagent
        sync_all_providers_to_chipagent(db)
    except Exception as exc:
        print(f"[vpn_service] Warning: Failed to sync provider catalog to ChipAgent: {exc}")


def check_service_health(setting: AntiVpnSetting) -> Dict[str, Any]:
    """Probe sing-box Clash API and Antigravity-Manager HTTP availability."""
    singbox_online = False
    singbox_version: Optional[str] = None
    singbox_error: Optional[str] = None

    api_base = (setting.singbox_api_url or SINGBOX_API_URL).rstrip("/")
    try:
        req = urllib.request.Request(f"{api_base}/version", method="GET")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=2.5) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            singbox_online = True
            singbox_version = str(payload.get("version") or "online")
    except Exception as exc:
        singbox_error = str(exc)

    antigravity_online = False
    antigravity_error: Optional[str] = None
    ag_base = (setting.antigravity_url or ANTIGRAVITY_INTERNAL_URL).rstrip("/")
    headers: Dict[str, str] = {}
    if ANTIGRAVITY_API_KEY:
        headers["Authorization"] = f"Bearer {ANTIGRAVITY_API_KEY}"

    for path in ("/health", "/v1/models", "/"):
        try:
            req = urllib.request.Request(f"{ag_base}{path}", headers=headers, method="GET")
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(req, timeout=2.5) as resp:
                if resp.status < 500:
                    antigravity_online = True
                    antigravity_error = None
                    break
        except urllib.error.HTTPError as http_err:
            # 401/403/404 confirms the Antigravity HTTP gateway is up and listening.
            if http_err.code < 500:
                antigravity_online = True
                antigravity_error = None
                break
            antigravity_error = f"HTTP {http_err.code}: {http_err.reason}"
        except Exception as exc:
            antigravity_error = str(exc)

    return {
        "singbox_online": singbox_online,
        "singbox_version": singbox_version,
        "singbox_error": singbox_error,
        "antigravity_online": antigravity_online,
        "antigravity_url": ag_base,
        "antigravity_error": antigravity_error,
    }


def _probe_clash_delay(api_base: str, proxy_tag: str = "proxy-node") -> Tuple[Optional[int], Optional[str]]:
    """Query sing-box Clash API delay endpoint for the active proxy outbound."""
    encoded_tag = urllib.parse.quote(proxy_tag, safe="")
    test_url = urllib.parse.quote("https://www.gstatic.com/generate_204", safe="")
    endpoint = f"{api_base.rstrip('/')}/proxies/{encoded_tag}/delay?url={test_url}&timeout=5000"
    try:
        req = urllib.request.Request(endpoint, method="GET")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=7.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            delay = data.get("delay")
            if isinstance(delay, (int, float)) and delay >= 0:
                return int(delay), None
            return None, f"Unexpected delay payload: {data}"
    except urllib.error.HTTPError as http_err:
        body = ""
        try:
            body = http_err.read().decode("utf-8", errors="ignore")[:200]
        except Exception:
            pass
        return None, f"Clash API delay HTTP {http_err.code}: {body or http_err.reason}"
    except Exception as exc:
        return None, f"Clash API delay probe failed: {exc}"


def _format_location(country: Optional[str], code: Optional[str], region: Optional[str], city: Optional[str]) -> str:
    """Format normalized GeoIP datacenter location string in English."""
    parts: List[str] = []
    if country:
        parts.append(f"{country} ({code})" if code else country)
    elif code:
        parts.append(code)
    sub_parts: List[str] = []
    for val in (region, city):
        if val and val not in sub_parts:
            sub_parts.append(val)
    if sub_parts:
        parts.append(", ".join(sub_parts))
    return " - ".join(parts) if parts else "Unknown"


def _probe_geoip_via_proxy(proxy_url: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Query GeoIP services through the sing-box proxy to inspect exit IP and datacenter location."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url}))
    headers = {"User-Agent": "ChipATE-VPN-Probe/1.0"}
    errors: List[str] = []

    providers = [
        (
            "ip-api",
            "http://ip-api.com/json/?fields=status,message,country,countryCode,regionName,city,isp,org,as,query",
        ),
        ("ipwho", "https://ipwho.is/"),
        ("ipinfo", "https://ipinfo.io/json"),
    ]

    for name, url in providers:
        t0 = time.monotonic()
        try:
            req = urllib.request.Request(url, headers=headers, method="GET")
            with opener.open(req, timeout=8.0) as resp:
                rtt_ms = int((time.monotonic() - t0) * 1000)
                data = json.loads(resp.read().decode("utf-8"))

            if name == "ip-api":
                if data.get("status") != "success":
                    errors.append(f"ip-api failed: {data.get('message') or 'unknown'}")
                    continue
                return {
                    "exit_ip": data.get("query"),
                    "location": _format_location(
                        data.get("country"), data.get("countryCode"), data.get("regionName"), data.get("city")
                    ),
                    "isp": data.get("org") or data.get("isp") or data.get("as"),
                    "rtt_ms": rtt_ms,
                }, None

            if name == "ipwho":
                if data.get("success") is False:
                    errors.append(f"ipwho failed: {data.get('message') or 'unknown'}")
                    continue
                conn = data.get("connection") or {}
                return {
                    "exit_ip": data.get("ip"),
                    "location": _format_location(
                        data.get("country"), data.get("country_code"), data.get("region"), data.get("city")
                    ),
                    "isp": conn.get("org") or conn.get("isp") or conn.get("asn"),
                    "rtt_ms": rtt_ms,
                }, None

            if name == "ipinfo":
                if not data.get("ip"):
                    errors.append("ipinfo returned empty IP")
                    continue
                return {
                    "exit_ip": data.get("ip"),
                    "location": _format_location(None, data.get("country"), data.get("region"), data.get("city")),
                    "isp": data.get("org"),
                    "rtt_ms": rtt_ms,
                }, None
        except Exception as exc:
            errors.append(f"{name}: {exc}")

    return None, "; ".join(errors) if errors else "GeoIP lookup failed"


def probe_active_vpn_node(db: Session, setting: AntiVpnSetting, node: VpnNode) -> Dict[str, Any]:
    """Measure current proxy latency and resolve VPN datacenter location for the active node."""
    now = datetime.now(timezone.utc)
    if not setting.enabled:
        return {
            "ok": False,
            "node_id": node.id,
            "node_tag": node.tag,
            "error": "Anti + VPN switch is currently disabled. Enable it before testing latency and location.",
            "checked_at": now,
        }

    if setting.active_node_id != node.id:
        return {
            "ok": False,
            "node_id": node.id,
            "node_tag": node.tag,
            "error": "Selected node is not currently active in sing-box. Activate the node first.",
            "checked_at": now,
        }

    delay_ms, delay_err = _probe_clash_delay(setting.singbox_api_url or SINGBOX_API_URL, "proxy-node")
    geo_info, geo_err = _probe_geoip_via_proxy(setting.singbox_proxy_url or SINGBOX_PROXY_URL)

    final_delay = delay_ms if delay_ms is not None else (geo_info.get("rtt_ms") if geo_info else None)
    exit_ip = geo_info.get("exit_ip") if geo_info else None
    location = geo_info.get("location") if geo_info else None
    isp = geo_info.get("isp") if geo_info else None

    err_parts = [e for e in (delay_err if delay_ms is None else None, geo_err) if e]
    combined_err = "; ".join(err_parts) if err_parts else None
    ok = (final_delay is not None) and (geo_info is not None)

    node.last_delay_ms = final_delay
    node.last_exit_ip = exit_ip
    node.last_location = location
    node.last_isp = str(isp)[:256] if isp else None
    node.last_check_error = combined_err[:512] if combined_err else None
    node.last_checked_at = now
    node.updated_at = now
    db.commit()
    db.refresh(node)

    return {
        "ok": ok,
        "node_id": node.id,
        "node_tag": node.tag,
        "delay_ms": final_delay,
        "exit_ip": exit_ip,
        "location": location,
        "isp": node.last_isp,
        "error": combined_err,
        "checked_at": now,
    }


def _ag_request(
    setting: AntiVpnSetting,
    method: str,
    path: str,
    payload: Optional[Dict[str, Any]] = None,
    timeout: float = 15.0,
) -> Any:
    """Execute an authenticated internal HTTP request against Antigravity-Manager Admin API."""
    base_url = (setting.antigravity_url or ANTIGRAVITY_INTERNAL_URL).rstrip("/")
    admin_secret = (ANTIGRAVITY_WEB_PASSWORD or ANTIGRAVITY_API_KEY or "").strip()
    headers: Dict[str, str] = {"Content-Type": "application/json"}
    if admin_secret:
        headers["Authorization"] = f"Bearer {admin_secret}"

    data_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(f"{base_url}{path}", data=data_bytes, headers=headers, method=method.upper())
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore").strip()
            return json.loads(raw) if raw else {"ok": True}
    except urllib.error.HTTPError as http_err:
        raw_err = ""
        try:
            raw_err = http_err.read().decode("utf-8", errors="ignore").strip()
            parsed_err = json.loads(raw_err)
            if isinstance(parsed_err, dict):
                detail = parsed_err.get("error") or parsed_err.get("message") or parsed_err.get("detail")
                if detail:
                    raise ValueError(str(detail))
        except ValueError:
            raise
        except Exception:
            pass
        raise ValueError(f"Antigravity HTTP {http_err.code}: {raw_err[:240] or http_err.reason}")
    except Exception as exc:
        raise ValueError(f"Antigravity request failed: {exc}")


def ag_list_accounts(setting: AntiVpnSetting) -> Dict[str, Any]:
    """List managed accounts from Antigravity-Manager."""
    data = _ag_request(setting, "GET", "/api/accounts", timeout=8.0)
    if isinstance(data, dict):
        return {
            "accounts": data.get("accounts") or [],
            "current_account_id": data.get("current_account_id"),
        }
    return {"accounts": [], "current_account_id": None}


def ag_prepare_oauth_url(setting: AntiVpnSetting, client_key: str = "antigravity_enterprise") -> Dict[str, str]:
    """Generate a Google OAuth authorization URL and state token for headless login."""
    q = urllib.parse.urlencode({"oauthClientKey": client_key}) if client_key else ""
    path = f"/api/auth/url?{q}" if q else "/api/auth/url"
    data = _ag_request(setting, "GET", path, timeout=10.0)
    auth_url = data if isinstance(data, str) else str((data or {}).get("url") or "")
    if not auth_url:
        raise ValueError("Antigravity-Manager returned an empty OAuth URL")
    query_params = urllib.parse.parse_qs(urllib.parse.urlparse(auth_url).query)
    state = query_params.get("state", [""])[0]
    redirect_uri = query_params.get("redirect_uri", [""])[0]
    return {"url": auth_url, "state": state, "redirect_uri": redirect_uri}


def ag_submit_oauth_callback(
    setting: AntiVpnSetting,
    callback_input: str,
    fallback_state: Optional[str] = None,
) -> Any:
    """Parse OAuth callback URL or authorization code and submit it to Antigravity-Manager."""
    raw = (callback_input or "").strip()
    if not raw:
        raise ValueError("Callback URL or authorization code cannot be empty")

    code = raw
    state = (fallback_state or "").strip() or None
    if "://" in raw or "code=" in raw:
        parsed_url = urllib.parse.urlparse(raw if "://" in raw else f"http://localhost/?{raw.lstrip('?')}")
        qs = urllib.parse.parse_qs(parsed_url.query)
        if qs.get("error"):
            raise ValueError(f"OAuth provider returned error: {qs['error'][0]}")
        if qs.get("code"):
            code = qs["code"][0].strip()
        if qs.get("state"):
            state = qs["state"][0].strip()

    if not code:
        raise ValueError("No authorization code found in callback input")

    payload: Dict[str, Any] = {"code": code}
    if state:
        payload["state"] = state
    try:
        return _ag_request(setting, "POST", "/api/accounts/oauth/submit-code", payload=payload, timeout=30.0)
    except ValueError as exc:
        msg = str(exc)
        if "invalid_grant" in msg:
            raise ValueError(
                f"{msg} (Note: Google authorization codes are single-use and may have expired or been consumed by another local process listening on the callback port. Please generate a fresh OAuth link and retry.)"
            )
        raise


def ag_import_accounts(setting: AntiVpnSetting, content: str, email: Optional[str] = None) -> Any:
    """Import one or more Antigravity accounts via refresh token or exported JSON."""
    raw = (content or "").strip()
    if not raw:
        raise ValueError("Import content cannot be empty")

    if raw.startswith("[") or raw.startswith("{"):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON format: {exc.msg}")

        if isinstance(parsed, list):
            return _ag_request(setting, "POST", "/api/accounts/batch-import", payload={"entries": parsed}, timeout=30.0)
        if isinstance(parsed, dict) and isinstance(parsed.get("accounts"), list):
            return _ag_request(
                setting, "POST", "/api/accounts/batch-import", payload={"entries": parsed["accounts"]}, timeout=30.0
            )
        if isinstance(parsed, dict) and isinstance(parsed.get("entries"), list):
            return _ag_request(
                setting, "POST", "/api/accounts/batch-import", payload={"entries": parsed["entries"]}, timeout=30.0
            )
        if isinstance(parsed, dict):
            rt = parsed.get("refresh_token") or parsed.get("refreshToken")
            if rt:
                return _ag_request(
                    setting,
                    "POST",
                    "/api/accounts",
                    payload={"email": parsed.get("email") or email or "", "refreshToken": str(rt).strip()},
                    timeout=30.0,
                )
        raise ValueError("Unrecognized accounts JSON structure")

    return _ag_request(
        setting,
        "POST",
        "/api/accounts",
        payload={"email": (email or "").strip(), "refreshToken": raw},
        timeout=30.0,
    )


def ag_refresh_accounts(setting: AntiVpnSetting) -> Any:
    """Trigger quota and token refresh for all accounts in Antigravity-Manager."""
    return _ag_request(setting, "POST", "/api/accounts/refresh", payload={}, timeout=30.0)


def ag_switch_account(setting: AntiVpnSetting, account_id: str) -> Any:
    """Switch active account in Antigravity-Manager."""
    return _ag_request(setting, "POST", "/api/accounts/switch", payload={"accountId": account_id}, timeout=15.0)


def ag_delete_account(setting: AntiVpnSetting, account_id: str) -> Any:
    """Delete an account from Antigravity-Manager."""
    encoded_id = urllib.parse.quote(account_id, safe="")
    return _ag_request(setting, "DELETE", f"/api/accounts/{encoded_id}", timeout=15.0)
