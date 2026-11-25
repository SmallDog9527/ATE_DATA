from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Boolean, Float, Text, DateTime, ForeignKey
from app.core.database import Base


class AiProviderConfig(Base):
    """Database model for LLM provider configurations (supports public and per-user bindings)."""
    __tablename__ = "ai_provider_configs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    provider_key = Column(String(64), nullable=False, index=True)
    display_name = Column(String(128), nullable=False)
    base_url = Column(String(512), nullable=False)
    api_key = Column(String(512), nullable=True, default="")
    models_json = Column(Text, nullable=True, default="[]")
    is_default = Column(Boolean, default=False)
    enabled = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class AiSystemSetting(Base):
    """Database model for global AI assistant, agent, vision, tool, and program index settings."""
    __tablename__ = "ai_system_settings"

    id = Column(Integer, primary_key=True, index=True)
    agent_name = Column(String(128), nullable=False, default="ChipAgent")
    system_prompt = Column(Text, nullable=True, default="")
    temperature = Column(String(32), nullable=True, default="0.7")
    compress_threshold = Column(Float, nullable=False, default=1.0)
    max_rounds = Column(Integer, nullable=False, default=20)
    max_execution_time = Column(Integer, nullable=False, default=300)
    tool_timeout = Column(Integer, nullable=False, default=30)
    context_max_tokens = Column(Integer, nullable=False, default=80000)
    nas_root = Column(String(512), nullable=True, default=r"\\192.168.1.111\Tester")
    vision_enabled = Column(Boolean, nullable=False, default=True)
    vision_url = Column(String(512), nullable=True, default="http://192.168.12.170:8083/v1")
    vision_model = Column(String(128), nullable=True, default="glm-ocr")
    vision_key = Column(String(512), nullable=True, default="")
    tools_enabled_json = Column(Text, nullable=True, default="{}")
    skills_enabled_json = Column(Text, nullable=True, default="{}")
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
