from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import auth, lots, products, analysis, users, feedback, reports, programs, specs, tools
from app.api.routes import settings as settings_router
from app.api.routes import todo

app = FastAPI(
    title="Chip ATE Analysis System",
    version="0.3.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router,             prefix="/api")
app.include_router(lots.router,             prefix="/api")
app.include_router(products.router,         prefix="/api")
app.include_router(analysis.router,         prefix="/api")
app.include_router(users.router,            prefix="/api")
app.include_router(feedback.router,         prefix="/api")
app.include_router(reports.router,          prefix="/api")
app.include_router(settings_router.router,  prefix="/api")
app.include_router(programs.router,         prefix="/api")
app.include_router(specs.router,            prefix="/api")
app.include_router(tools.router,            prefix="/api")
app.include_router(todo.router,             prefix="/api")

from app.api.routes import ft_yield, ai_config, ai_db, vpn, token_stats
app.include_router(ft_yield.router,         prefix="/api")
app.include_router(ai_config.router,        prefix="/api")
app.include_router(ai_db.router,            prefix="/api")
app.include_router(vpn.router,              prefix="/api")
app.include_router(token_stats.router,      prefix="/api")



@app.on_event("startup")
def on_startup():
    """应用启动时初始化数据库表 & 启动 FTP 定时调度器"""
    from app.core.database import engine, Base
    import app.models  # noqa: 确保所有 model 已注册
    Base.metadata.create_all(bind=engine)

    # 动态检测并增加版本更新内容字段
    from sqlalchemy import text
    with engine.connect() as conn:
        try:
            conn.execute(text("ALTER TABLE system_settings ADD COLUMN IF NOT EXISTS version_update_content VARCHAR"))
            conn.execute(text("ALTER TABLE pgs_uploads ADD COLUMN IF NOT EXISTS datasheet_filename VARCHAR"))
            conn.execute(text("ALTER TABLE pgs_uploads ADD COLUMN IF NOT EXISTS datasheet_path VARCHAR"))
            conn.execute(text("ALTER TABLE pgs_uploads ADD COLUMN IF NOT EXISTS sbl_input TEXT"))
            conn.execute(text("ALTER TABLE pgs_uploads ADD COLUMN IF NOT EXISTS remark VARCHAR"))
            conn.execute(text("ALTER TABLE datasheet_parameters ADD COLUMN IF NOT EXISTS remark VARCHAR"))
            # Update existing ksht/KSHT records to HTKS
            conn.execute(text("UPDATE lots SET osat_name = 'HTKS' WHERE osat_name IN ('ksht', 'KSHT')"))
            conn.execute(text("UPDATE osat_configs SET name = 'HTKS' WHERE name IN ('ksht', 'KSHT')"))
            conn.execute(text("UPDATE lots SET osat_name = 'Chipmore' WHERE osat_name = 'chipmore'"))
            conn.execute(text("UPDATE osat_configs SET name = 'Chipmore' WHERE name = 'chipmore'"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS receive_alerts BOOLEAN DEFAULT FALSE"))
            conn.execute(text("ALTER TABLE ftp_scan_snapshots ADD COLUMN IF NOT EXISTS data_success_count INTEGER DEFAULT 0"))
            conn.execute(text("ALTER TABLE ftp_scan_snapshots ADD COLUMN IF NOT EXISTS summary_success_count INTEGER DEFAULT 0"))
            # Requeue unfinished FTP logs on startup so a service restart does not permanently burn
            # a file's retry quota. The interruption is system-caused, not a source failure.
            conn.execute(text("UPDATE ftp_upload_logs SET status = 'pending', error_msg = NULL, uploaded_at = now() WHERE status IN ('processing', 'downing', 'pending')"))
            conn.execute(text("UPDATE lots SET status = 'failed' WHERE status IN ('processing', 'pending')"))
            # Auto-convert existing failed 0-byte logs to skipped
            conn.execute(text("UPDATE ftp_upload_logs SET status = 'skipped', error_msg = 'Remote file is empty (0 bytes)' WHERE status = 'failed' AND (error_msg ILIKE '%0 bytes%' OR error_msg ILIKE '%Remote file is empty%')"))
            # Upgrade legacy default agent_name to ChipAgent
            conn.execute(
                text("UPDATE ai_system_settings SET agent_name = 'ChipAgent' WHERE agent_name = :legacy_name"),
                {"legacy_name": "\u5c0f\u82af"},
            )
            conn.commit()
        except Exception:
            conn.rollback()

    # Record system startup timestamp to Redis
    try:
        from zoneinfo import ZoneInfo
        from datetime import datetime
        import json
        from app.core.redis_client import get_redis
        r = get_redis()
        sh_now = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S")
        r.set("system:last_restart_time", sh_now)
        restart_entry = json.dumps({"restart_time": sh_now, "message": "System backend service restarted"})
        r.lpush("system:restart_history", restart_entry)
        r.ltrim("system:restart_history", 0, 99)
    except Exception as e:
        print(f"[system_startup] Warning: Could not record restart time to Redis: {e}")

    from app.tasks.ftp_scheduler import start_scheduler
    start_scheduler()

    # Sync persisted Anti + VPN sing-box runtime configuration on startup
    try:
        from app.core.database import SessionLocal
        from app.models.vpn_config import AntiVpnSetting, VpnNode
        from app.services.vpn_service import apply_singbox_config
        db = SessionLocal()
        try:
            vpn_cfg = db.query(AntiVpnSetting).first()
            if vpn_cfg:
                active_node = None
                if vpn_cfg.active_node_id is not None:
                    active_node = db.query(VpnNode).filter(VpnNode.id == vpn_cfg.active_node_id).first()
                apply_singbox_config(enabled=bool(vpn_cfg.enabled), active_node=active_node)

            # Sync all enabled LLM provider catalogs into ChipAgent DSH routing on startup
            try:
                from app.api.routes.ai_config import sync_all_providers_to_chipagent
                sync_all_providers_to_chipagent(db)
            except Exception as exc:
                print(f"[system_startup] Warning: Failed to sync provider catalog to ChipAgent: {exc}")
        finally:
            db.close()
    except Exception as exc:
        print(f"[system_startup] Warning: Failed to sync sing-box configuration: {exc}")


@app.on_event("shutdown")
def on_shutdown():
    """应用关闭时停止调度器"""
    from app.tasks.ftp_scheduler import stop_scheduler
    stop_scheduler()


@app.get("/")
def root():
    return {"status": "ok", "message": "Chip ATE System Running"}

@app.get("/health")
def health():
    return {"status": "healthy"}
