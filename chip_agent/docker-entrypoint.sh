#!/bin/sh
set -e

SEED_DIR="/app/.seed"

mkdir -p /app/data/knowledge /app/data/logs /app/data/Temp /app/data/evolution /app/data/skills
mkdir -p /app/home/skills /app/home/profiles/web /app/sessions /app/workspace/users

# Seed /app/data on initial empty volume or backfill missing template files without clobbering user configs
if [ -d "${SEED_DIR}/data" ]; then
  cp -rn "${SEED_DIR}/data/." /app/data/ 2>/dev/null || cp -r --no-clobber "${SEED_DIR}/data/." /app/data/ 2>/dev/null || true
fi

# Ensure pre-built knowledge index and offline embedding cache exist inside the volume
if [ ! -f /app/data/knowledge/kb.db ] && [ -f "${SEED_DIR}/data/knowledge/kb.db" ]; then
  cp -a "${SEED_DIR}/data/knowledge/." /app/data/knowledge/
fi
if [ ! -d /app/data/fastembed_cache ] && [ -d "${SEED_DIR}/data/fastembed_cache" ]; then
  cp -a "${SEED_DIR}/data/fastembed_cache" /app/data/
fi

# Seed /app/home non-destructively so shared skills, settings, and .env exist on fresh servers
if [ -d "${SEED_DIR}/home" ]; then
  cp -rn "${SEED_DIR}/home/." /app/home/ 2>/dev/null || cp -r --no-clobber "${SEED_DIR}/home/." /app/home/ 2>/dev/null || true
fi

# Always keep DSH web profile runtime patch & manifests synced with the current image version,
# then re-apply any persisted models/API settings saved in /app/data/config.json
if [ -d "${SEED_DIR}/home/profiles/web" ]; then
  for f in cordis.patch.yml cordis.yml package.json pnpm-lock.yaml pnpm-workspace.yaml .npmrc; do
    if [ -f "${SEED_DIR}/home/profiles/web/${f}" ]; then
      cp -f "${SEED_DIR}/home/profiles/web/${f}" "/app/home/profiles/web/${f}"
    fi
  done
fi

if [ -f /app/data/config.json ]; then
  PYTHONPATH=/app/backend CHIP_HOME=/app DSH_HOME=/app/home CHIP_DATA_DIR=/app/data /opt/venv/bin/python3 -c "
from services import config_service
from routes.chat_dsh import _sync_dsh_config, _sync_providers_catalog_to_cordis
cfg = config_service.get_config()
if cfg.get('providers_catalog'):
    _sync_providers_catalog_to_cordis(
        cfg.get('providers_catalog') or [],
        default_route=str(cfg.get('default_route') or 'halo'),
        default_model=str(cfg.get('model') or ''),
    )
elif cfg.get('models') or cfg.get('api_url') or cfg.get('model'):
    _sync_dsh_config(
        api_key=str(cfg.get('api_key') or ''),
        api_url=str(cfg.get('api_url') or ''),
        model=str(cfg.get('model') or ''),
        models=cfg.get('models'),
        provider_name=str(cfg.get('provider_name') or ''),
    )
" || true
fi

# Seed default shared skills without overwriting evolved/user skills
if [ -d "${SEED_DIR}/home/skills" ]; then
  for skill in "${SEED_DIR}/home/skills/"*.md; do
    [ -e "$skill" ] || continue
    base=$(basename "$skill")
    if [ ! -e "/app/home/skills/${base}" ]; then
      cp -f "$skill" "/app/home/skills/${base}"
    fi
    if [ ! -e "/app/data/skills/${base}" ]; then
      cp -f "$skill" "/app/data/skills/${base}"
    fi
  done
fi

# Ensure shared MCP workspace sample files exist under /app/workspace if empty
if [ -d "${SEED_DIR}/workspace" ] && [ -z "$(ls -A /app/workspace/users 2>/dev/null)" ]; then
  cp -rn "${SEED_DIR}/workspace/." /app/workspace/ 2>/dev/null || true
fi

exec "$@"
