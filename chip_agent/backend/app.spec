# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec: 打包后端为单文件 exe
包含 backend/ + gui/ 资源（soul.md/skills/knowledge/projects）
"""
import os

ROOT = os.path.dirname(os.path.abspath(SPEC))
PROJECT_ROOT = os.path.dirname(ROOT)
GUI_DIR = os.path.join(PROJECT_ROOT, 'gui')
FRONTEND_DIST = os.path.join(PROJECT_ROOT, 'frontend', 'dist')

a = Analysis(
    ['app.py'],
    pathex=[ROOT],
    binaries=[],
    datas=[
        # gui/ 资源
        (os.path.join(GUI_DIR, 'soul.md'), 'gui'),
        (os.path.join(GUI_DIR, 'config.json'), 'gui'),
        (os.path.join(GUI_DIR, 'skills'), 'gui/skills'),
        (os.path.join(GUI_DIR, 'knowledge'), 'gui/knowledge'),
        (os.path.join(GUI_DIR, 'projects'), 'gui/projects'),
        (os.path.join(GUI_DIR, 'icons'), 'gui/icons'),
        # 前端构建产物
        (FRONTEND_DIST, 'frontend/dist'),
    ],
    hiddenimports=[
        'fastapi',
        'uvicorn',
        'httpx',
        'sqlite3',
        'yaml',
        'cryptography',
        'pydantic',
        'starlette',
        'routes',
        'routes.chat_dsh',
        'routes.config',
        'routes.ocr',
        'routes.agent',
        'routes.tms',
        'routes.programs',
        'routes.projects',
        'services',
        'services.config_service',
        'services.program_service',
        'services.project_service',
        'services.agent',
        'services.agent.db',
        'services.agent.memory',
        'services.agent.skills',
        'services.agent.knowledge',
        'services.agent.projects',
        'services.agent.batch_parser',
        'services.agent.image_tools',
        'services.agent.program_scanner',
        'services.agent.tms_client',
        'services.agent.callbacks',
        'services.agent.context',
        'services.agent.document_tools',
        'services.agent.osat_ftp',
        # 懒加载模块：函数内 import，PyInstaller 静态分析可能漏掉，必须显式列出
        'services.agent.sandbox',
        'services.agent.api_select',
        'services.agent.curator',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='backend',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
