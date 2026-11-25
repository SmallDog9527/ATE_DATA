# -*- coding: utf-8 -*-
"""
backend.services.agent —— Agent 核心包。

从 gui/ 迁移而来。当前**活的**部分（被 backend 路由 / mcp_server 使用）：
  - db: DBManager 数据库管理
  - memory: 用户记忆系统
  - skills: 技能包管理
  - knowledge: 文档检索 RAG
  - projects: 项目管理
  - batch_parser: 批次号解析
  - document_tools: 文档解析（/api/document/parse 用）
  - image_tools: 图片 OCR 识别
  - program_scanner: 程序库扫描
  - tms_client / osat_ftp: 数据源客户端
  - sandbox: 沙盒与敏感路径判定
  - api_select: API 选择（原在 core.py）
  - curator: 技能生命周期

已删除（2026-09-11，旧 Agent 主循环死链，无任何可达入口）：
  core.py（ChipAgent）/ harness.py（子代理编排）/ agent_service.py（旧 SSE 桥接）
  以及仅被它们引用的 prompt.py / netlist_parser.py / skill_generator.py / local_data.py

资源路径（soul.md/skills/knowledge/projects）仍在 data/ 目录。
"""
import os
import sys

# ── 项目根目录（兼容 PyInstaller 冻结环境）────────────────────────────────
if getattr(sys, 'frozen', False):
    # PyInstaller 打包后：sys._MEIPASS 指向临时解压目录
    PROJECT_ROOT = sys._MEIPASS
    AGENT_DIR = os.path.join(PROJECT_ROOT, 'backend', 'services', 'agent')
    BACKEND_DIR = os.path.join(PROJECT_ROOT, 'backend')
else:
    AGENT_DIR = os.path.dirname(os.path.abspath(__file__))
    BACKEND_DIR = os.path.dirname(os.path.dirname(AGENT_DIR))
    PROJECT_ROOT = os.path.dirname(BACKEND_DIR)

GUI_DIR = os.path.join(PROJECT_ROOT, "data")

# 资源路径
SOUL_FILE = os.path.join(GUI_DIR, "soul.md")
SKILLS_DIR = os.path.join(GUI_DIR, "skills")
KB_DIR = os.path.join(GUI_DIR, "knowledge")
PROJECTS_DIR = os.path.join(GUI_DIR, "projects")
INDEX_FILE = os.path.join(KB_DIR, "index.json")

__all__ = [
    "GUI_DIR", "SOUL_FILE", "SKILLS_DIR", "KB_DIR", "PROJECTS_DIR", "INDEX_FILE",
    "DBManager",
]

# ⚠️ core.py / harness.py / agent_service.py 已删除（2026-09-11）。
# 它们构成旧 Agent 主循环（ChipAgent.chat()）的完整死链：唯一入口 run_chat() 无任何调用者，
# harness 只被 core.py 自己的工具触发（闭环）。逐符号核实见
# docs/CODE_REVIEW_2026-09-11.md 第 11.1.1 节。
# 原先这里有一行 `from .core import ChipAgent, TOOL_META, get_tool_meta, filter_tools_by_config`，
# 其唯一作用就是让这批死代码在启动时被加载；删除后不影响任何活路径。
# 若将来要恢复旧 Agent，请从 git 历史取回这三个文件。
from .db import DBManager
from .callbacks import AgentCallbacks, safe_call
from .context import manage_context, count_messages_tokens
