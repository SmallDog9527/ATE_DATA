"""Runtime paths and network settings shared by the desktop backend.

Every default is derived from the installation directory.  Environment
variables remain available for administrators and tests.
"""
from __future__ import annotations

import json
import os
from pathlib import Path


INSTALL_ROOT = Path(
    os.environ.get("CHIP_HOME")
    or Path(__file__).resolve().parent.parent
).resolve()
DATA_DIR = Path(os.environ.get("CHIP_DATA_DIR") or INSTALL_ROOT / "data").resolve()
HOME_DIR = Path(os.environ.get("DSH_HOME") or INSTALL_ROOT / "home").resolve()
SESSION_DIR = Path(
    os.environ.get("DSH_SESSION_ROOT") or INSTALL_ROOT / "sessions"
).resolve()
WORKSPACE_DIR = Path(
    os.environ.get("DSH_WORKSPACE") or INSTALL_ROOT / "workspace"
).resolve()
EXPORT_DIR = Path(
    os.environ.get("CHIP_EXPORT_DIR") or DATA_DIR / "exports"
).resolve()

BACKEND_HOST = os.environ.get("BIND_HOST", "0.0.0.0").strip() or "0.0.0.0"
BACKEND_PORT = int(os.environ.get("PORT", "1234"))
DSH_HTTP_URL = os.environ.get("DSH_BACKEND_URL", "http://127.0.0.1:5175").rstrip("/")
DSH_WS_URL = os.environ.get("DSH_BACKEND_WS", "ws://127.0.0.1:5175").rstrip("/")


def _read_app_version() -> str:
    try:
        value = json.loads((INSTALL_ROOT / "version.json").read_text(encoding="utf-8-sig"))
        version = str(value.get("version", "")).strip()
        return version or "unknown"
    except (OSError, ValueError, TypeError):
        return "unknown"


APP_VERSION = _read_app_version()


def is_within(path: os.PathLike[str] | str, root: os.PathLike[str] | str) -> bool:
    """Return True when *path* is equal to or below *root* after resolution."""
    try:
        return os.path.commonpath((os.path.realpath(path), os.path.realpath(root))) == os.path.realpath(root)
    except (OSError, ValueError, TypeError):
        return False
