import json
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.core.ip_utils import extract_client_ip
from app.models.user import User
from app.models.vpn_config import AntiVpnSetting, VpnNode
from app.schemas.vpn import (
    AntiVpnOverviewOut,
    AntiVpnToggleIn,
    AntigravityAccountImportIn,
    AntigravityAccountSwitchIn,
    AntigravityOAuthSubmitIn,
    ServiceHealthOut,
    VpnCheckIn,
    VpnCheckOut,
    VpnNodeImportIn,
    VpnNodeOut,
)
from app.services.user_log_service import record_user_log
from app.services.vpn_service import (
    ANTIGRAVITY_PORT,
    ag_delete_account,
    ag_import_accounts,
    ag_list_accounts,
    ag_prepare_oauth_url,
    ag_refresh_accounts,
    ag_submit_oauth_callback,
    ag_switch_account,
    apply_singbox_config,
    check_service_health,
    ensure_anti_vpn_setting,
    parse_singbox_nodes,
    probe_active_vpn_node,
    sync_antigravity_provider,
)

router = APIRouter(prefix="/settings/anti-vpn", tags=["anti-vpn"])


def _serialize_nodes(nodes: List[VpnNode], active_node_id: int | None) -> List[VpnNodeOut]:
    """Convert VpnNode ORM rows into schema models."""
    return [
        VpnNodeOut(
            id=n.id,
            tag=n.tag,
            protocol_type=n.protocol_type,
            server=n.server,
            server_port=n.server_port,
            source=n.source,
            is_active=(n.id == active_node_id),
            last_delay_ms=n.last_delay_ms,
            last_exit_ip=n.last_exit_ip,
            last_location=n.last_location,
            last_isp=n.last_isp,
            last_check_error=n.last_check_error,
            last_checked_at=n.last_checked_at,
            created_at=n.created_at,
        )
        for n in nodes
    ]


def _build_overview(db: Session, setting: AntiVpnSetting) -> AntiVpnOverviewOut:
    """Build complete Anti + VPN overview payload for admin settings UI."""
    nodes = db.query(VpnNode).order_by(VpnNode.id.desc()).all()
    health_dict = check_service_health(setting)
    return AntiVpnOverviewOut(
        enabled=bool(setting.enabled),
        active_node_id=setting.active_node_id,
        antigravity_url=setting.antigravity_url,
        antigravity_public_port=ANTIGRAVITY_PORT,
        nodes=_serialize_nodes(nodes, setting.active_node_id),
        health=ServiceHealthOut(**health_dict),
        updated_by=setting.updated_by,
        updated_at=setting.updated_at,
    )


@router.get("", response_model=AntiVpnOverviewOut)
def get_anti_vpn_overview(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Retrieve Anti + VPN status, node inventory, and container health (admin only)."""
    setting = ensure_anti_vpn_setting(db)
    return _build_overview(db, setting)


@router.put("/toggle", response_model=AntiVpnOverviewOut)
def toggle_anti_vpn(
    body: AntiVpnToggleIn,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    """Enable or disable Anti + VPN routing and synchronize sing-box and provider state (admin only)."""
    setting = ensure_anti_vpn_setting(db)
    active_node = None
    if setting.active_node_id is not None:
        active_node = db.query(VpnNode).filter(VpnNode.id == setting.active_node_id).first()

    if body.enabled and active_node is None:
        first_node = db.query(VpnNode).order_by(VpnNode.id.desc()).first()
        if first_node:
            active_node = first_node
            setting.active_node_id = first_node.id

    ok, err = apply_singbox_config(enabled=body.enabled, active_node=active_node)
    if not ok:
        raise HTTPException(status_code=400, detail=f"Failed to apply sing-box configuration: {err}")

    setting.enabled = body.enabled
    setting.updated_by = admin_user.username
    setting.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(setting)

    sync_antigravity_provider(db, setting)
    record_user_log(
        db=db,
        user=admin_user,
        action="UPDATE",
        target_type="ANTI_VPN",
        target_name="Anti + VPN",
        detail=f"Toggled Anti + VPN state to {'enabled' if body.enabled else 'disabled'}",
        ip_address=extract_client_ip(request),
    )
    return _build_overview(db, setting)


@router.post("/nodes/import")
def import_vpn_nodes(
    body: VpnNodeImportIn,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    """Parse and import sing-box outbound node(s) from uploaded JSON file or clipboard text (admin only)."""
    setting = ensure_anti_vpn_setting(db)
    try:
        parsed_nodes = parse_singbox_nodes(body.content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    created_nodes: List[VpnNode] = []
    for item in parsed_nodes:
        row = VpnNode(
            tag=item["tag"],
            protocol_type=item["protocol_type"],
            server=item["server"],
            server_port=item["server_port"],
            outbound_json=json.dumps(item["outbound"], ensure_ascii=False),
            source=body.source,
        )
        db.add(row)
        created_nodes.append(row)

    db.commit()
    for row in created_nodes:
        db.refresh(row)

    activated_node = created_nodes[0] if (body.activate and created_nodes) else None
    if activated_node:
        if setting.enabled:
            ok, err = apply_singbox_config(enabled=True, active_node=activated_node)
            if not ok:
                for row in created_nodes:
                    db.delete(row)
                db.commit()
                raise HTTPException(status_code=400, detail=f"sing-box rejected imported node configuration: {err}")
        setting.active_node_id = activated_node.id
        setting.updated_by = admin_user.username
        setting.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(setting)

    record_user_log(
        db=db,
        user=admin_user,
        action="UPLOAD",
        target_type="ANTI_VPN",
        target_name=activated_node.tag if activated_node else f"{len(created_nodes)} nodes",
        detail=f"Imported {len(created_nodes)} VPN node(s) via {body.source}",
        ip_address=extract_client_ip(request),
    )
    return {
        "imported_count": len(created_nodes),
        "overview": _build_overview(db, setting),
    }


@router.post("/nodes/{node_id}/activate", response_model=AntiVpnOverviewOut)
def activate_vpn_node(
    node_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    """Switch active sing-box outbound node (admin only)."""
    setting = ensure_anti_vpn_setting(db)
    node = db.query(VpnNode).filter(VpnNode.id == node_id).first()
    if not node:
        raise HTTPException(status_code=404, detail="VPN node not found")

    if setting.enabled:
        ok, err = apply_singbox_config(enabled=True, active_node=node)
        if not ok:
            raise HTTPException(status_code=400, detail=f"Failed to activate node in sing-box: {err}")

    setting.active_node_id = node.id
    setting.updated_by = admin_user.username
    setting.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(setting)

    record_user_log(
        db=db,
        user=admin_user,
        action="UPDATE",
        target_type="ANTI_VPN",
        target_name=node.tag,
        detail=f"Activated VPN node '{node.tag}' ({node.protocol_type})",
        ip_address=extract_client_ip(request),
    )
    return _build_overview(db, setting)


@router.delete("/nodes/{node_id}", response_model=AntiVpnOverviewOut)
def delete_vpn_node(
    node_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    """Delete an imported VPN node and fall back cleanly if it was active (admin only)."""
    setting = ensure_anti_vpn_setting(db)
    node = db.query(VpnNode).filter(VpnNode.id == node_id).first()
    if not node:
        raise HTTPException(status_code=404, detail="VPN node not found")

    was_active = setting.active_node_id == node_id
    node_tag = node.tag
    db.delete(node)
    db.commit()

    if was_active:
        next_node = db.query(VpnNode).order_by(VpnNode.id.desc()).first()
        setting.active_node_id = next_node.id if next_node else None
        if setting.enabled:
            apply_singbox_config(enabled=(next_node is not None), active_node=next_node)
            if next_node is None:
                setting.enabled = False
                sync_antigravity_provider(db, setting)
        setting.updated_by = admin_user.username
        setting.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(setting)

    record_user_log(
        db=db,
        user=admin_user,
        action="DELETE",
        target_type="ANTI_VPN",
        target_name=node_tag,
        detail=f"Deleted VPN node '{node_tag}'",
        ip_address=extract_client_ip(request),
    )
    return _build_overview(db, setting)


@router.post("/check", response_model=VpnCheckOut)
def check_vpn_latency_and_location(
    body: VpnCheckIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Probe active VPN node latency and exit datacenter location through sing-box (admin only)."""
    setting = ensure_anti_vpn_setting(db)
    target_id = body.node_id or setting.active_node_id
    if not target_id:
        raise HTTPException(status_code=400, detail="No VPN node selected or available")

    node = db.query(VpnNode).filter(VpnNode.id == target_id).first()
    if not node:
        raise HTTPException(status_code=404, detail="VPN node not found")

    result = probe_active_vpn_node(db, setting, node)
    return VpnCheckOut(**result)


@router.get("/antigravity/accounts")
def list_antigravity_accounts(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """List Antigravity-Manager accounts for headless Linux administration (admin only)."""
    setting = ensure_anti_vpn_setting(db)
    try:
        return ag_list_accounts(setting)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.get("/antigravity/oauth-url")
def get_antigravity_oauth_url(
    client_key: str = "antigravity_enterprise",
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Prepare Google OAuth authorization URL for remote/headless browser login (admin only)."""
    setting = ensure_anti_vpn_setting(db)
    try:
        return ag_prepare_oauth_url(setting, client_key=client_key)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.post("/antigravity/oauth-submit")
def submit_antigravity_oauth_callback(
    body: AntigravityOAuthSubmitIn,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    """Submit pasted OAuth callback URL or authorization code to complete headless login (admin only)."""
    setting = ensure_anti_vpn_setting(db)
    try:
        res = ag_submit_oauth_callback(setting, body.callback_input, body.state)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    record_user_log(
        db=db,
        user=admin_user,
        action="UPDATE",
        target_type="ANTI_VPN",
        target_name="Antigravity OAuth",
        detail="Completed headless OAuth callback submission",
        ip_address=extract_client_ip(request),
    )
    return {"ok": True, "result": res, "accounts": ag_list_accounts(setting)}


@router.post("/antigravity/accounts/import")
def import_antigravity_accounts(
    body: AntigravityAccountImportIn,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    """Import Antigravity accounts via refresh_token or exported JSON (admin only)."""
    setting = ensure_anti_vpn_setting(db)
    try:
        res = ag_import_accounts(setting, body.content, body.email)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    record_user_log(
        db=db,
        user=admin_user,
        action="UPLOAD",
        target_type="ANTI_VPN",
        target_name="Antigravity Accounts",
        detail="Imported Antigravity account credentials",
        ip_address=extract_client_ip(request),
    )
    return {"ok": True, "result": res, "accounts": ag_list_accounts(setting)}


@router.post("/antigravity/accounts/refresh")
def refresh_antigravity_accounts(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    """Refresh all Antigravity account tokens and quotas (admin only)."""
    setting = ensure_anti_vpn_setting(db)
    try:
        res = ag_refresh_accounts(setting)
        return {"ok": True, "result": res, "accounts": ag_list_accounts(setting)}
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@router.post("/antigravity/accounts/switch")
def switch_antigravity_account(
    body: AntigravityAccountSwitchIn,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    """Switch active Antigravity account (admin only)."""
    setting = ensure_anti_vpn_setting(db)
    try:
        res = ag_switch_account(setting, body.account_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    record_user_log(
        db=db,
        user=admin_user,
        action="UPDATE",
        target_type="ANTI_VPN",
        target_name=body.account_id,
        detail=f"Switched active Antigravity account to {body.account_id}",
        ip_address=extract_client_ip(request),
    )
    return {"ok": True, "result": res, "accounts": ag_list_accounts(setting)}


@router.delete("/antigravity/accounts/{account_id}")
def remove_antigravity_account(
    account_id: str,
    request: Request,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
):
    """Delete an Antigravity account (admin only)."""
    setting = ensure_anti_vpn_setting(db)
    try:
        res = ag_delete_account(setting, account_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    record_user_log(
        db=db,
        user=admin_user,
        action="DELETE",
        target_type="ANTI_VPN",
        target_name=account_id,
        detail=f"Deleted Antigravity account {account_id}",
        ip_address=extract_client_ip(request),
    )
    return {"ok": True, "result": res, "accounts": ag_list_accounts(setting)}
