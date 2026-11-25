from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Boolean, Text, DateTime
from app.core.database import Base


class AntiVpnSetting(Base):
    """Singleton database model for Anti-Gravity + sing-box VPN integration settings."""
    __tablename__ = "anti_vpn_settings"

    id = Column(Integer, primary_key=True, index=True)
    enabled = Column(Boolean, nullable=False, default=False)
    active_node_id = Column(Integer, nullable=True)
    antigravity_url = Column(String(256), nullable=False, default="http://antigravity-manager:8045")
    singbox_proxy_url = Column(String(256), nullable=False, default="http://sing-box:7890")
    singbox_api_url = Column(String(256), nullable=False, default="http://sing-box:9090")
    updated_by = Column(String(128), nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class VpnNode(Base):
    """Database model storing imported sing-box outbound nodes and probe telemetry."""
    __tablename__ = "vpn_nodes"

    id = Column(Integer, primary_key=True, index=True)
    tag = Column(String(128), nullable=False, index=True)
    protocol_type = Column(String(64), nullable=False)
    server = Column(String(256), nullable=True)
    server_port = Column(Integer, nullable=True)
    outbound_json = Column(Text, nullable=False)
    source = Column(String(32), nullable=False, default="clipboard")
    last_delay_ms = Column(Integer, nullable=True)
    last_exit_ip = Column(String(64), nullable=True)
    last_location = Column(String(256), nullable=True)
    last_isp = Column(String(256), nullable=True)
    last_check_error = Column(String(512), nullable=True)
    last_checked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
