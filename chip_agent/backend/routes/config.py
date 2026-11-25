"""Configuration API for the desktop application."""
from __future__ import annotations

import logging
import os
import shutil
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from runtime_config import SESSION_DIR
from services import config_service
from services import skill_market

logger = logging.getLogger("config")
router = APIRouter(prefix="/api/config", tags=["config"])


@router.get("")
async def get_config():
    try:
        return JSONResponse(config_service.get_config_safe())
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


@router.get("/sandbox-status")
async def get_sandbox_status(api_target: str | None = None):
    try:
        status = config_service._sandbox_status_api(config_service.get_config(), api_target)
        return JSONResponse(status or {"error": "sandbox status unavailable"})
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


class SaveConfigBody(BaseModel):
    api_url: str | None = None
    api_key: str | None = None
    model: str | None = None
    temperature: str | None = None
    agent_name: str | None = None
    system_prompt: str | None = None
    username: str | None = None
    password: str | None = None
    datatype: str | None = None
    external_apis: list | None = None
    vision_api: dict | None = None
    context_window: int | None = None
    compress_threshold: float | None = None
    model_params: dict | None = None
    agent_preset: str | None = None
    reasoning_effort: str | None = None
    models: list | None = None
    provider_name: str | None = None
    programRoot: str | None = None  # NAS test program root directory


@router.put("")
async def save_config(body: SaveConfigBody):
    """Atomically persist configuration and synchronise the live DSH profile."""
    try:
        from routes.chat_dsh import _normalize_model_entries, _sync_dsh_config

        updates = {key: value for key, value in body.model_dump().items() if value is not None}
        requested_threshold = updates.pop("compress_threshold", None)
        requested_models = updates.pop("models", None)
        requested_provider_name = updates.pop("provider_name", None)
        if requested_models is not None:
            normalized_models = _normalize_model_entries(requested_models, default_model=str(updates.get("model") or ""))
            updates["models"] = normalized_models
            requested_models = normalized_models
        if requested_provider_name is not None:
            updates["provider_name"] = str(requested_provider_name).strip()
        if requested_threshold is not None:
            if not 0.3 <= requested_threshold <= 1.0:
                return JSONResponse({"error": "compress_threshold must be between 0.3 and 1.0"}, status_code=422)
            agent = dict((config_service.get_config().get("agent") or {}))
            agent["compress_threshold"] = requested_threshold
            updates["agent"] = agent

        result = config_service.save_config(updates)
        if result.get("error"):
            return JSONResponse(result, status_code=500)

        fresh = config_service.get_config()
        sync_result = _sync_dsh_config(
            api_key=str(fresh.get("api_key") or ""),
            api_url=str(fresh.get("api_url") or ""),
            model=str(fresh.get("model") or ""),
            system_prompt=str(fresh.get("system_prompt") or ""),
            compress_threshold=requested_threshold,
            models=requested_models if requested_models is not None else fresh.get("models"),
            provider_name=str(requested_provider_name or fresh.get("provider_name") or ""),
        )
        result["dsh_sync"] = sync_result
        return JSONResponse(result)
    except Exception as exc:
        logger.exception("configuration save failed")
        return JSONResponse({"error": str(exc)}, status_code=500)


class ProvidersCatalogBody(BaseModel):
    providers_catalog: list[dict[str, Any]] = []
    default_route: str = "halo"
    default_model: str = ""


@router.put("/providers-catalog")
async def sync_providers_catalog(body: ProvidersCatalogBody):
    """Persist full multi-provider catalog in config.json and update live DSH cordis.patch.yml."""
    try:
        from routes.chat_dsh import _sync_providers_catalog_to_cordis

        catalog = list(body.providers_catalog or [])
        updates: dict[str, Any] = {
            "providers_catalog": catalog,
            "default_route": body.default_route or "halo",
        }
        primary = next((c for c in catalog if c.get("route_key") == (body.default_route or "halo")), None)
        if not primary and catalog:
            primary = catalog[0]
        if primary:
            updates["api_url"] = primary.get("base_url") or ""
            updates["provider_name"] = primary.get("display_name") or ""
            if primary.get("api_key"):
                updates["api_key"] = primary.get("api_key")
            models = primary.get("models") or []
            updates["models"] = models
            if body.default_model:
                updates["model"] = body.default_model
            elif models and isinstance(models[0], dict) and models[0].get("id"):
                updates["model"] = models[0]["id"]

        result = config_service.save_config(updates)
        sync_res = _sync_providers_catalog_to_cordis(
            catalog,
            default_route=updates.get("default_route") or "halo",
            default_model=str(updates.get("model") or ""),
        )
        return JSONResponse({"ok": True, "dsh_sync": sync_res, "config": result})
    except Exception as exc:
        logger.exception("providers catalog sync failed")
        return JSONResponse({"error": str(exc)}, status_code=500)


@router.get("/ftp")
async def get_ftp():
    try:
        return JSONResponse(config_service.get_ftp_config())
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


@router.get("/memory")
async def get_memory():
    try:
        return JSONResponse(config_service.get_memory())
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


@router.post("/memory/clear-history")
async def clear_history():
    try:
        result = config_service.clear_history()
        root = str(SESSION_DIR)
        if os.path.isdir(root):
            for workspace in os.scandir(root):
                if not workspace.is_dir() or not workspace.name.startswith("--"):
                    continue
                for session in os.scandir(workspace.path):
                    if session.is_dir() and session.name.startswith("chipagent-"):
                        shutil.rmtree(session.path)
        return JSONResponse(result)
    except Exception as exc:
        logger.exception("history clear failed")
        return JSONResponse({"error": str(exc)}, status_code=500)


@router.get("/skills")
async def get_skills():
    try:
        return JSONResponse(config_service.get_skills())
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


class SkillDetailSaveBody(BaseModel):
    name: str
    content: str


@router.get("/skills-detail")
async def get_skills_detail():
    """Return full skill list including markdown body content."""
    try:
        from runtime_config import DATA_DIR
        skills_dir = os.path.join(str(DATA_DIR), "skills")
        result = []
        if os.path.isdir(skills_dir):
            for fname in sorted(os.listdir(skills_dir)):
                if not fname.endswith(".md") or fname.startswith("_"):
                    continue
                fpath = os.path.join(skills_dir, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as handle:
                        content = handle.read()
                except Exception:
                    content = ""
                name = fname[:-3]
                desc = config_service._extract_desc(fpath)
                result.append({"name": name, "desc": desc, "content": content})
        return JSONResponse(result)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


@router.post("/skills-detail")
async def save_skill_detail(body: SkillDetailSaveBody):
    """Save or create a skill markdown file in the skills directory."""
    try:
        from runtime_config import DATA_DIR, HOME_DIR
        safe_name = os.path.basename(body.name.strip().replace(".md", ""))
        if not safe_name:
            return JSONResponse({"error": "Invalid skill name"}, status_code=400)
        for base_dir in (os.path.join(str(DATA_DIR), "skills"), os.path.join(str(HOME_DIR), "skills")):
            os.makedirs(base_dir, exist_ok=True)
            with open(os.path.join(base_dir, f"{safe_name}.md"), "w", encoding="utf-8") as handle:
                handle.write(body.content)
        config_service._skills_cache = None
        return JSONResponse({"ok": True, "name": safe_name})
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


@router.delete("/skills-detail/{skill_name}")
async def delete_skill_detail(skill_name: str):
    """Delete a skill markdown file from the skills directory."""
    try:
        from runtime_config import DATA_DIR, HOME_DIR
        safe_name = os.path.basename(skill_name.strip().replace(".md", ""))
        for base_dir in (os.path.join(str(DATA_DIR), "skills"), os.path.join(str(HOME_DIR), "skills")):
            target = os.path.join(base_dir, f"{safe_name}.md")
            if os.path.isfile(target):
                os.remove(target)
        config_service._skills_cache = None
        return JSONResponse({"ok": True, "deleted": safe_name})
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


# ─── 技能广场（NAS 市场）──────────────────────────────────────────────────
@router.get("/skill-market")
async def skill_market_list():
    try:
        return JSONResponse(skill_market.list_market())
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


class SkillFileBody(BaseModel):
    file: str


@router.post("/skill-market/install")
async def skill_market_install(body: SkillFileBody):
    try:
        return JSONResponse(skill_market.install(body.file))
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


@router.post("/skill-market/uninstall")
async def skill_market_uninstall(body: SkillFileBody):
    try:
        return JSONResponse(skill_market.uninstall(body.file))
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


@router.get("/tools")
async def get_tools():
    try:
        return JSONResponse(config_service.get_tools())
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


class SaveToolsBody(BaseModel):
    tools_enabled: dict[str, bool]


@router.put("/tools")
async def save_tools(body: SaveToolsBody):
    try:
        return JSONResponse(config_service.save_tools_enabled(body.tools_enabled))
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


class TestConnBody(BaseModel):
    api_url: str | None = None
    api_key: str | None = None


@router.post("/test-connection")
async def test_connection(body: TestConnBody):
    try:
        api_key = body.api_key or str(config_service.get_config().get("api_key") or "")
        return JSONResponse(config_service.test_connection(body.api_url or "", api_key))
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)
