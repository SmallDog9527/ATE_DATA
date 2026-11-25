from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class AntiVpnToggleIn(BaseModel):
    enabled: bool


class VpnNodeImportIn(BaseModel):
    content: str = Field(..., min_length=2, description="Raw JSON text from file or clipboard")
    source: str = Field(default="clipboard", pattern="^(file|clipboard)$")
    activate: bool = True


class VpnCheckIn(BaseModel):
    node_id: Optional[int] = None


class VpnNodeOut(BaseModel):
    id: int
    tag: str
    protocol_type: str
    server: Optional[str] = None
    server_port: Optional[int] = None
    source: str
    is_active: bool = False
    last_delay_ms: Optional[int] = None
    last_exit_ip: Optional[str] = None
    last_location: Optional[str] = None
    last_isp: Optional[str] = None
    last_check_error: Optional[str] = None
    last_checked_at: Optional[datetime] = None
    created_at: Optional[datetime] = None


class ServiceHealthOut(BaseModel):
    singbox_online: bool = False
    singbox_version: Optional[str] = None
    singbox_error: Optional[str] = None
    antigravity_online: bool = False
    antigravity_url: str = ""
    antigravity_error: Optional[str] = None


class AntiVpnOverviewOut(BaseModel):
    enabled: bool
    active_node_id: Optional[int] = None
    antigravity_url: str
    antigravity_public_port: int = 8046
    nodes: List[VpnNodeOut] = []
    health: ServiceHealthOut
    updated_by: Optional[str] = None
    updated_at: Optional[datetime] = None


class VpnCheckOut(BaseModel):
    ok: bool
    node_id: Optional[int] = None
    node_tag: Optional[str] = None
    delay_ms: Optional[int] = None
    exit_ip: Optional[str] = None
    location: Optional[str] = None
    isp: Optional[str] = None
    error: Optional[str] = None
    checked_at: Optional[datetime] = None


class AntigravityOAuthSubmitIn(BaseModel):
    callback_input: str = Field(..., min_length=4, description="Full callback URL or authorization code")
    state: Optional[str] = None


class AntigravityAccountImportIn(BaseModel):
    content: str = Field(..., min_length=4, description="Refresh token string or accounts JSON")
    email: Optional[str] = None


class AntigravityAccountSwitchIn(BaseModel):
    account_id: str = Field(..., min_length=1)
