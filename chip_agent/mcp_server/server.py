# -*- coding: utf-8 -*-
"""
ChipAgent → DeepSeek Harness 的 MCP 桥接服务器

把ChipAgent后端现有工具以 MCP (streamable-http) 协议暴露给 dsh。
设计原则：工具实现一行不改 —— 直接 import ChipAgent services/agent 里的
DBManager / knowledge / program_scanner / skills 等模块，薄壳转发。

启动：
    python server.py            # 端口 8765
鉴权：
    校验 X-Auth header（与 CHIP_AGENT_TOKEN 环境变量比对；未设 token 则不校验）
"""
import os
import sys
import json
import re
import time
import logging
from pathlib import Path

# ── 把ChipAgent backend 加进 sys.path，复用其模块 ──────────────────
INSTALL_ROOT = Path(os.environ.get("CHIP_HOME") or Path(__file__).resolve().parent.parent).resolve()
DATA_DIR = Path(os.environ.get("CHIP_DATA_DIR") or INSTALL_ROOT / "data").resolve()
HOME_DIR = Path(os.environ.get("DSH_HOME") or INSTALL_ROOT / "home").resolve()
CHIP_AGENT_BACKEND = os.environ.get("CHIP_AGENT_BACKEND", str(INSTALL_ROOT / "backend"))
if CHIP_AGENT_BACKEND not in sys.path:
    sys.path.insert(0, CHIP_AGENT_BACKEND)

from mcp.server.fastmcp import FastMCP
from starlette.applications import Starlette
from starlette.routing import Mount
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
import contextlib
import uvicorn

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
logger = logging.getLogger("chipagent-mcp")

AUTH_TOKEN = os.environ.get("CHIP_AGENT_TOKEN", "")

# 识图工具允许的扩展名白名单（与 backend/services/agent/image_tools.py 保持一致）。
# 必须白名单：否则 vision_read 会变成"任意文件读取 + 外发"通道。
_ALLOWED_IMAGE_EXTS = ('.png', '.jpg', '.jpeg', '.bmp', '.gif', '.webp', '.tif', '.tiff')

mcp: FastMCP = FastMCP("chipagent", json_response=True, stateless_http=True)


# ── 惰性初始化ChipAgent DBManager（首次调用时建连） ────────────────
_db = None

def _get_db():
    global _db
    if _db is None:
        from services.agent.db import DBManager
        _db = DBManager()
    return _db



# ── FTP 实连兜底：元数据库空时直接浏览 OSAT FTP ───────────────
# 背景：ftp_files 元数据表依赖人工导入，长期为空。2026-10-28 起账号已配置
# （data/ftp_config.json 17 家），复用 services.agent.osat_ftp 实连浏览。
# CP 数据落点：UCD-CP→/CP_DATA（ACCOTEST 下 300+ WL 产品）、CMC→/CMC/DATALOG、
# HTJS→/CP Report、HTKS_SH→/Datalog-HTKS/HTKS/CP Report、Chipmore_SH→/Datalog-CM/CP_MAP。

def _ftp_live_rows(factory: str = "", product: str = "") -> dict:
    try:
        from services.agent.osat_ftp import ftp_client
    except Exception as e:
        return {"count": 0, "rows": [], "source": "live", "error": f"osat_ftp 不可用: {e}"}
    facs = ftp_client.factories
    names = sorted(f.name for f in facs)
    if not factory:
        return {"count": 0, "rows": [], "source": "live", "factories": names,
                "hint": "元数据库为空。请给出 factory 实连浏览，CP 数据常用：UCD-CP、CMC、HTJS、HTKS_SH、Chipmore_SH"}
    f = next((x for x in facs if x.name.lower() == factory.lower()), None)
    if f is None:
        return {"count": 0, "rows": [], "source": "live",
                "error": f"未配置工厂 {factory}", "factories": names}
    try:
        prods = ftp_client.list_products(f)
    except Exception as e:
        return {"count": 0, "rows": [], "source": "live",
                "error": f"{factory} 连接失败: {str(e)[:120]}", "factories": names}
    if product:
        top = [p for p in prods if product.lower() in p.lower()]
        if not top:
            # 两层结构（UCD-CP：/CP_DATA/ACCOTEST/<产品>/<批次>，产品藏在子目录下）：
            # 下钻一层再筛（2026-10-28 HL7613 实测发现顶层匹配不到）
            for sub in prods:
                try:
                    for c in ftp_client.list_files(f, sub):
                        if c.get("is_dir") and product.lower() in c["name"].lower():
                            top.append(f"{sub}/{c['name']}")
                except Exception:
                    continue
        prods = top
    rows = []
    for p in prods[:5]:
        try:
            for fi in ftp_client.list_files(f, p)[:30]:
                rows.append({"factory": f.name, "product": p, "filename": fi.get("name"),
                             "is_dir": fi.get("is_dir"),
                             "date": "", "size": fi.get("size"), "downloaded": False})
        except Exception:
            continue
    return {"count": len(rows), "rows": rows[:50], "source": "live",
            "product_dirs": prods[:30],
            "note": "实连 OSAT FTP；rows 含目录(is_dir=true，如批次号)与文件。"
                    "UCD-CP 结构=/CP_DATA/ACCOTEST/产品/批次，批次目录多为空壳（无datalog文件，"
                    "CP 数据本体仍需 Data Center 截图通路）；UCD 服务器有连接频率限制，勿连续刷"}


_ATE_BACKEND_URL = (
    os.environ.get("ATE_BACKEND_URL")
    or os.environ.get("ATE_DB_API_URL")
    or "http://127.0.0.1:8000"
).rstrip("/")


def _call_ate_db(method: str, path: str, params: dict = None, json_body: dict = None):
    """调用 ATE 平台后端只读数据库接口 (/api/ai-db/*)。"""
    import httpx
    url = f"{_ATE_BACKEND_URL}{path}"
    try:
        with httpx.Client(timeout=20.0) as client:
            if method.upper() == "GET":
                resp = client.get(url, params=params)
            else:
                resp = client.post(url, json=json_body)
            if resp.status_code >= 400:
                try:
                    detail = resp.json().get("detail", resp.text)
                except Exception:
                    detail = resp.text
                return {"ok": False, "error": f"HTTP {resp.status_code}: {detail}"}
            return resp.json()
    except Exception as e:
        return {"ok": False, "error": f"连接 ATE 数据库接口失败 ({url}): {e}"}


def _run_chip_tool(name: str, args: dict):
    """数据类工具转发（已移除 TMS，直连 ATE 平台 PostgreSQL 数据库）。"""
    db = _get_db()
    if name == "get_yield_stats":
        return _call_ate_db("GET", "/api/ai-db/yield-stats", params={
            "product": args.get("product", ""),
            "data_type": args.get("data_type", ""),
        })

    if name == "get_batch_details":
        return _call_ate_db("GET", "/api/ai-db/batch-details", params={
            "batch_id": args.get("batch_id", ""),
            "program": args.get("version", ""),
        })

    if name == "get_chip_info":
        return _call_ate_db("GET", "/api/ai-db/chip-info", params={
            "chip": args.get("chip", ""),
        })

    if name == "query_mail_reports":
        # 邮件测试报告搜索（2026-10-28）：读 mail.db（Outlook/IMAP 双通道同步的同一个库）
        import sqlite3 as _sql, glob as _glob
        _mail_db = DATA_DIR / "mail" / "mail.db"
        if not _mail_db.exists():
            return {"count": 0, "rows": [], "error": "邮件库不存在，请在邮件面板等首次同步完成"}
        kws = [k for k in re.split(r"[\s,，;；]+", args.get("keywords", "")) if k]
        days = int(args.get("days") or 30)
        need_att = bool(args.get("need_attachment"))
        since = time.time() - days * 86400
        db = _sql.connect(str(_mail_db)); db.row_factory = _sql.Row
        try:
            rows = db.execute(
                "SELECT subject, sender_name, sender_email, received_at, attachment_names,"
                " message_id, source FROM messages WHERE received_at > ?"
                + (" AND has_attachments = 1" if need_att else "")
                + " ORDER BY received_at DESC LIMIT 300", (since,)).fetchall()
        finally:
            db.close()
        out = []
        for r in rows:
            subj = r["subject"] or ""
            if kws and not any(k.lower() in subj.lower() for k in kws):
                continue
            try:
                atts = json.loads(r["attachment_names"] or "[]")
            except Exception:
                atts = []
            # 匹配已落盘的附件文件（data/mail_attachments/<...>/<文件>）
            files = []
            if atts:
                tag = (r["message_id"] or "")[5:13]
                if tag:
                    files = [os.path.basename(x) for x in _glob.glob(str(DATA_DIR / "mail_attachments" / ("*" + tag) / "*"))]
            out.append({"subject": subj, "sender": r["sender_name"] or r["sender_email"],
                        "date": time.strftime("%Y-%m-%d %H:%M", time.localtime(r["received_at"] or 0)),
                        "attachments": atts, "files": files, "source": r["source"]})
            if len(out) >= 30:
                break
        return {"count": len(out), "rows": out, "note": "附件文件在 data/mail_attachments/，可用 run_python 读取解析"}

    if name == "query_ftp_files":
        factory = args.get("factory", "")
        product = args.get("product", "")
        files = db.query_ftp_files(factory=factory, product=product)
        if not files:
            # 元数据库为空（无导入管道）→ 直连 OSAT FTP 实时浏览（2026-10-28）
            return _ftp_live_rows(factory, product)
        out = [{
            "factory": r.get("factory"), "product": r.get("product"),
            "filename": r.get("filename"), "date": r.get("file_date"),
            "size": r.get("file_size"), "downloaded": r.get("is_downloaded"),
        } for r in files[:20]]
        return {"count": len(files), "rows": out, "source": "cache"}

    raise ValueError(f"unknown tool: {name}")


# ── 数据类工具（直连 ATE 平台 PostgreSQL 数据库，仅只读） ──────

@mcp.tool()
def get_database_schema() -> str:
    """获取 ATE 平台 PostgreSQL 数据库核心表结构（lots、test_items、bin_summary 等）及字段说明、查询注意事项。"""
    return json.dumps(_call_ate_db("GET", "/api/ai-db/schema"), ensure_ascii=False)


@mcp.tool()
def query_database_sql(sql: str, max_rows: int = 1000) -> str:
    """执行只读 SQL 查询（仅支持 SELECT / WITH 查询，严禁任何写操作）直接从 ATE 平台 PostgreSQL 数据库获取晶圆/批次、测试项参数（mean/stdev/cpk/limit 等）、ProbeCard、Site 数据。
    注意：
    1) lots 表请加 status = 'processed'；
    2) Summary Excel 行通常没有 test_items，查参数 mean/site 时需 JOIN test_items 或加 EXISTS (SELECT 1 FROM test_items ...)。"""
    return json.dumps(
        _call_ate_db("POST", "/api/ai-db/query", json_body={"sql": sql, "max_rows": max_rows}),
        ensure_ascii=False,
    )


@mcp.tool()
def query_lot_param_stats(
    product: str = "",
    programs: list[str] | None = None,
    probecard: str = "",
    lot_id: str = "",
    data_type: str = "",
    min_die_count: int | None = None,
    recent_wafers_per_card: int | None = None,
    limit_wafers: int = 200,
    param_names: list[str] | None = None,
    sites: list[int] | None = None,
    date_from: str = "",
    date_to: str = "",
) -> str:
    """结构化查询 ATE 数据库中的 Wafer/Lot 与分 Site 测试参数统计（mean/stdev/min/max/cpk）。
    支持按 programs（如 ['HL5085CP00_103KM_A00_V10', 'HL5085CP00_103KM_A00_V09']）、min_die_count（如 3000）、recent_wafers_per_card（每块 ProbeCard 取最近 N 片 Wafer，如 3）、param_names（参数名列表）、sites（如 [1,2,3,4]，0 为全 Site 汇总）筛选。"""
    payload = {
        "product": product or None,
        "programs": programs or None,
        "probecard": probecard or None,
        "lot_id": lot_id or None,
        "data_type": data_type or None,
        "min_die_count": min_die_count,
        "recent_wafers_per_card": recent_wafers_per_card,
        "limit_wafers": limit_wafers,
        "param_names": param_names or None,
        "sites": sites if sites is not None else None,
        "date_from": date_from or None,
        "date_to": date_to or None,
        "require_test_items": True,
    }
    return json.dumps(_call_ate_db("POST", "/api/ai-db/lot-param-stats", json_body=payload), ensure_ascii=False)


@mcp.tool()
def get_yield_stats(product: str = "", data_type: str = "") -> str:
    """从 ATE 数据库按芯片型号/程序统计良率：总记录数、总批次数、总测试数、通过数、良率百分比。"""
    return json.dumps(_run_chip_tool("get_yield_stats", {"product": product, "data_type": data_type}), ensure_ascii=False)


@mcp.tool()
def get_batch_details(batch_id: str, version: str = "") -> str:
    """从 ATE 数据库按批次号(lot_id)查晶圆测试详情（含各 Wafer 良率、ProbeCard、程序等）。"""
    return json.dumps(_run_chip_tool("get_batch_details",
        {"batch_id": batch_id, "version": version}), ensure_ascii=False)


@mcp.tool()
def get_chip_info(chip: str) -> str:
    """从 ATE 数据库查芯片基本型号、程序、测试阶段、工厂及最新测试时间。"""
    return json.dumps(_run_chip_tool("get_chip_info", {"chip": chip}), ensure_ascii=False)


@mcp.tool()
def query_mail_reports(keywords: str = "", days: int = 30, need_attachment: bool = False) -> str:
    """搜索邮件里的测试报告/数据文件。keywords=关键词（产品号或"报告"等，如 'HL7613'、'CP 报告'），days=最近 N 天（默认30），need_attachment=true 只看带附件的邮件。数据来自邮件面板同步的邮箱（Outlook 或 IMAP 兜底）；附件文件已按关键词落盘在 data/mail_attachments/。返回 {subject, sender, date, attachments, files}。"""
    return json.dumps(_run_chip_tool("query_mail_reports",
        {"keywords": keywords, "days": days, "need_attachment": need_attachment}), ensure_ascii=False)


def query_ftp_files(factory: str = "", product: str = "") -> str:
    """查询 OSAT 工厂 FTP 测试数据文件。factory=工厂名（UCD/UCD-CP/CMC/HTJS/HTKS_SH/Chipmore_SH/LBS/GTK/Chipmore/JCAP/Carsem/JCET-SQ/JCET-CZ/V-TEST/CMC-1/TFME），product=产品关键词（如 HL1280WL）。本地元数据为空时自动实连工厂 FTP 浏览（source=live）。查 CP 数据用 UCD-CP（/CP_DATA，WL 系列晶圆产品）、CMC（SC01Q1）、HTJS、HTKS_SH、Chipmore_SH。"""
    return json.dumps(_run_chip_tool("query_ftp_files",
        {"factory": factory, "product": product}), ensure_ascii=False)


# ── 知识库 / 技能 / 程序库（直接 import ChipAgent模块） ─────────────

@mcp.tool()
def query_knowledge(query: str) -> str:
    """检索项目文档知识库（datasheet/测试方案/手册），返回最相关的几段文字（带来源+页码）。
    使用要点：数据手册多为英文，中文问法查不到时应改用英文术语重试（如 输入电容→input capacitor、
    静态电流→quiescent current、使能→enable），最多重试 1~2 次；若仍无命中就说明知识库中没有该信息，
    直接如实告知用户，不要反复换词空转检索。"""
    try:
        from services.agent.knowledge import search as kb_search, kb_status
        st = kb_status()
        if st.get('chunks', 0) == 0:
            return json.dumps({"found": False,
                "message": "知识库尚未建立索引，请先调用 kb_reindex 建立索引"}, ensure_ascii=False)
        results = kb_search(query, top_k=5)
        if not results:
            return json.dumps({"found": False,
                "message": "知识库中没有找到相关内容"}, ensure_ascii=False)
        return json.dumps({"found": True, "results": results}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"知识库检索失败: {e}"}, ensure_ascii=False)


@mcp.tool()
def kb_reindex(force: bool = False) -> str:
    """重建/增量更新知识库索引（扫描本地+NAS 数据手册等，切块并向量化）。
    后台执行不阻塞，返回后可用 kb_status 查进度。force=true 清空全量重建。"""
    try:
        from services.agent.knowledge import rebuild_async
        return json.dumps(rebuild_async(force=force), ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"启动重建失败: {e}"}, ensure_ascii=False)


@mcp.tool()
def kb_status() -> str:
    """查询知识库索引状态：文件数/块数/向量数、语义检索是否就绪、是否正在重建。"""
    try:
        from services.agent.knowledge import kb_status as _st
        return json.dumps(_st(), ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"查询状态失败: {e}"}, ensure_ascii=False)


@mcp.tool()
def search_program(keyword: str) -> str:
    """搜索网盘测试程序库（STS8200 test.cpp），按芯片型号/名称找测试程序。"""
    try:
        from services.agent.program_scanner import search_programs
        results = search_programs(keyword)
        if not results:
            return json.dumps({"success": True, "count": 0,
                "message": f"程序库中没有找到 '{keyword}' 相关的测试程序"}, ensure_ascii=False)
        programs = [{
            "name": p.get("name", ""), "chip": p.get("chip", ""),
            "version": p.get("version", ""), "temp": p.get("temp", ""),
            "is_qa": p.get("is_qa", False), "label": p.get("label", ""),
            "owner": p.get("owner", ""), "path": p.get("test_cpp", p.get("path", "")),
        } for p in results[:20]]
        return json.dumps({"success": True, "count": len(results),
            "programs": programs}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"搜索程序库失败: {e}"}, ensure_ascii=False)


@mcp.tool()
def load_skill_content(skill_name: str) -> str:
    """加载某个技能的完整内容。可用技能名：ATE测试程序生成、Datasheet参数提取、Git操作、Node脚本、Python数据处理、编程参考-编码规范、编程手册知识库、良率分析、前端设计品味、项目文档阅读、原理图查看。"""
    try:
        from services.agent.skills import load_skill, list_skills
        content = load_skill(skill_name)
        if content:
            return json.dumps({"success": True, "skill": skill_name,
                "content": content}, ensure_ascii=False)
        available = list_skills()
        return json.dumps({"error": f"技能 '{skill_name}' 不存在。可用技能：{available}。"
            "请不要再调用 load_skill_content，直接基于已有知识回答。",
            "stop_retry": True}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"加载技能失败: {e}"}, ensure_ascii=False)


def _find_project_dir(project: str):
    """定位项目目录。返回路径或 None。
    先在 PROJECTS_DIR 找，找不到再去 repo 根下的 data/projects 找（兼容大小写）。"""
    from services.agent.projects import PROJECTS_DIR
    import os
    candidates = [
        os.path.join(PROJECTS_DIR, project),
        os.path.join(PROJECTS_DIR, '..', '..', '..', 'data', 'projects', project),
    ]
    for p in list(candidates):
        base = os.path.dirname(p)
        name = os.path.basename(p)
        if os.path.isdir(base):
            for entry in os.listdir(base):
                if entry.lower() == name.lower() and os.path.isdir(os.path.join(base, entry)):
                    candidates.append(os.path.join(base, entry))
    seen = set()
    for path in candidates:
        real = os.path.realpath(path) if os.path.isdir(path) else None
        if real and real not in seen:
            seen.add(real)
            return real
    return None


def _get_allowed_root():
    """返回允许读写的根目录（整个 chip-agent 仓库）。"""
    return str(INSTALL_ROOT)


@mcp.tool()
def list_project_files(project: str, subdir: str = "") -> str:
    """列出项目文件夹里的文件。project=项目名; subdir=可选子目录相对路径（如 'data'、'docs'）。
    返回文件列表（含子目录），每项 {name, path, is_dir, size}。"""
    try:
        import os
        base = _find_project_dir(project)
        if base is None:
            return json.dumps({"error": f"项目 '{project}' 不存在"}, ensure_ascii=False)
        target = os.path.join(base, subdir) if subdir else base
        # 与同文件 read_project_file / write_project_file 保持一致：
        # realpath 前缀校验，禁止 subdir 用 ../ 越出项目目录
        base_real = os.path.realpath(base)
        target_real = os.path.realpath(target)
        if target_real != base_real and not target_real.startswith(base_real + os.sep):
            return json.dumps({"error": "路径非法（禁止目录穿越）"}, ensure_ascii=False)
        target = target_real
        if not os.path.isdir(target):
            return json.dumps({"error": f"子目录 '{subdir}' 不存在"}, ensure_ascii=False)
        items = []
        for name in sorted(os.listdir(target)):
            if name.startswith('.') and name not in ('.', '..'):
                continue
            full = os.path.join(target, name)
            rel = os.path.relpath(full, base)
            items.append({
                "name": name, "path": rel,
                "is_dir": os.path.isdir(full),
                "size": os.path.getsize(full) if os.path.isfile(full) else 0,
            })
        return json.dumps({"project": project, "base": base,
                           "files": items}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"列出文件失败: {e}"}, ensure_ascii=False)


@mcp.tool()
def read_project_file(project: str, path: str, max_bytes: int = 100000) -> str:
    """读取项目里的文件内容。project=项目名; path=相对路径（如 'data/projects/Hl7548/HL7548.NET'）。
    返回文件文本内容（UTF-8），超过 max_bytes 自动截断。"""
    try:
        import os
        # 安全校验：防目录穿越（允许在整个 chip-agent 仓库内读写）
        allowed_root = _get_allowed_root()
        full = os.path.realpath(os.path.join(allowed_root, path))
        if not full.startswith(allowed_root + os.sep) and full != allowed_root:
            return json.dumps({"error": "路径非法（禁止目录穿越）"}, ensure_ascii=False)
        # 凭据/密钥类文件一律拒绝：allowed_root 是整个安装根，其中含 home/.credentials.yaml 等
        try:
            from services.agent.sandbox import is_sensitive_path
            if is_sensitive_path(full):
                return json.dumps({"error": "拒绝读取：该路径属于凭据/密钥类敏感文件"}, ensure_ascii=False)
        except ImportError:
            pass
        if not os.path.isfile(full):
            return json.dumps({"error": f"文件不存在: {path}"}, ensure_ascii=False)
        size = os.path.getsize(full)
        with open(full, "r", encoding="utf-8", errors="replace") as f:
            content = f.read(max_bytes)
        truncated = size > max_bytes
        return json.dumps({"path": path, "size": size,
                           "truncated": truncated, "content": content}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"读取文件失败: {e}"}, ensure_ascii=False)


@mcp.tool()
def write_project_file(project: str, path: str, content: str) -> str:
    """往项目里写文件。project=项目名; path=相对路径; content=文件内容。
    自动创建父目录。返回 {ok, path, bytes_written}。"""
    try:
        import os
        base = _find_project_dir(project)
        if base is None:
            return json.dumps({"error": f"项目 '{project}' 不存在"}, ensure_ascii=False)
        full = os.path.realpath(os.path.join(base, path))
        # 必须带分隔符比较，否则同前缀的兄弟目录（HL7548 → HL7548x）会被放行
        base_real = os.path.realpath(base)
        if full != base_real and not full.startswith(base_real + os.sep):
            return json.dumps({"error": "路径非法（禁止目录穿越）"}, ensure_ascii=False)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(content)
        return json.dumps({"ok": True, "path": path,
                           "bytes_written": len(content.encode("utf-8"))}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"写入文件失败: {e}"}, ensure_ascii=False)


# ── 执行类：run_python（独立实现：时间戳落盘 + 超时 + 截断） ────

RUN_PY_WORKDIR = str(DATA_DIR / "mcp-workspace")


def _dsh_sandbox_mode() -> str:
    """读 dsh permission store（home/settings.yaml）的 defaultPreset 真值。
    返回 'sandbox'（workspace-write）或 'any_access'；读不到/解析失败按 any_access 处理
    （不额外设限——dsh 自身权限系统仍按其预设管控原生工具）。"""
    try:
        import yaml
        with open(HOME_DIR / "settings.yaml", "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        preset = (data.get("permission") or {}).get("defaultPreset") or ""
        return "sandbox" if (preset and preset != "danger-full-access") else "any_access"
    except Exception:
        return "any_access"


def _sandbox_dir() -> str:
    """ChipAgent沙盒目录（data/config.json 的 sandbox.sandbox_dir）。"""
    try:
        with open(DATA_DIR / "config.json", encoding="utf-8") as f:
            return str((json.load(f).get("sandbox") or {}).get("sandbox_dir") or "")
    except Exception:
        return ""


@mcp.tool()
def run_python(code: str, output_file: str = "") -> str:
    """执行 Python 代码处理数据/画图。代码写到 scripts_log 目录带时间戳保存后用本机 Python 运行。
    code=完整Python代码; output_file=可选，期望生成的相对文件名（会回传 file_exists/file_path）。
    注意：沙盒模式（设置→文件访问=沙盒）下，执行目录与产物被限制在沙盒目录内。"""
    import subprocess
    from datetime import datetime
    code = (code or "").strip()
    if not code:
        return json.dumps({"error": "代码为空"}, ensure_ascii=False)
    _timeout = 120
    _max_out = 30000
    sandboxed = _dsh_sandbox_mode() == "sandbox"
    base_dir = RUN_PY_WORKDIR
    if sandboxed:
        sb = _sandbox_dir()
        if not sb:
            return json.dumps({"error": "当前为沙盒模式，但未配置 sandbox_dir，拒绝执行"}, ensure_ascii=False)
        base_dir = sb
    scripts_dir = os.path.join(base_dir, "scripts_log")
    os.makedirs(scripts_dir, exist_ok=True)
    ts_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    tmp_py = os.path.join(scripts_dir, f"_run_py_{ts_str}.py")
    try:
        with open(tmp_py, "w", encoding="utf-8") as f:
            f.write(code)
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", tmp_py], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=_timeout, cwd=base_dir,
        )
        out = proc.stdout or ""
        err = proc.stderr or ""
        if len(out) > _max_out:
            out = out[:_max_out] + f"\n[输出截断，超过 {_max_out} 字符]"
        if len(err) > 5000:
            err = err[:5000] + "\n[截断]"
        msg = {"returncode": proc.returncode, "stdout": out, "mode": "sandbox" if sandboxed else "any_access"}
        if err:
            msg["stderr"] = err
        msg["script_saved"] = tmp_py
        if output_file:
            full = os.path.realpath(os.path.join(base_dir, output_file))
            if sandboxed and not full.startswith(os.path.realpath(base_dir)):
                return json.dumps({"error": "沙盒模式：output_file 禁止越出沙盒目录"}, ensure_ascii=False)
            msg["output_file"] = output_file
            msg["file_exists"] = os.path.exists(full)
            if msg["file_exists"]:
                msg["file_path"] = full
        return json.dumps(msg, ensure_ascii=False)
    except subprocess.TimeoutExpired:
        return json.dumps({"error": f"Python 执行超时({_timeout}s)"}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"Python 执行失败: {e}"}, ensure_ascii=False)


# ── 识图工具：调视觉模型(config.json 的 vision_api)识别图片 ──

def _load_vision_config():
    """读识图模型配置。局域网服务 key 可为空。"""
    try:
        cfg_path = os.path.join(DATA_DIR, "config.json")
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)
        vision = cfg.get("vision_api", {})
        if vision.get("enabled") and vision.get("url"):
            url = vision.get("url", "")
            is_lan = url.startswith("http://192.168") or url.startswith("http://10.") \
                or url.startswith("http://127.") or url.startswith("http://localhost")
            if not is_lan and not vision.get("key"):
                return None
            return vision
    except Exception:
        pass
    return None


@mcp.tool()
def vision_read(image_path: str, question: str = "") -> str:
    """识别图片内容（调用视觉模型）。传入图片的本地绝对路径和想问的问题。
    例: vision_read("D:/test/wafer_map.png", "这张晶圆图上有哪些缺陷分布?")
    question 留空则全量识别图中的文字和关键信息。支持 png/jpg/jpeg/bmp/gif/webp/tif/tiff。"""
    import base64
    import httpx
    if not image_path or not os.path.exists(image_path):
        return json.dumps({"error": f"图片不存在: {image_path}"}, ensure_ascii=False)
    # 安全：必须限定为图片扩展名。否则本工具会变成"任意文件读取 + 外发"通道——
    # 把 home/.credentials.yaml 之类当图片传给外部视觉模型即可外泄凭据。
    ext = os.path.splitext(image_path)[1].lower()
    if ext not in _ALLOWED_IMAGE_EXTS:
        return json.dumps({
            "error": f"只支持图片文件（{', '.join(_ALLOWED_IMAGE_EXTS)}）；"
                     f"当前扩展名: {ext or '无'}"}, ensure_ascii=False)
    # 安全：凭据/密钥类文件一律拒绝
    try:
        from services.agent.sandbox import is_sensitive_path
        if is_sensitive_path(image_path):
            return json.dumps({"error": "拒绝读取：该路径属于凭据/密钥类敏感文件"}, ensure_ascii=False)
    except ImportError:
        pass
    vision = _load_vision_config()
    if not vision or not vision.get("url"):
        return json.dumps({"error": "未配置识图模型（设置 → 模型供应商 → 识图配置）"}, ensure_ascii=False)
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".bmp": "image/bmp", ".gif": "image/gif", ".webp": "image/webp",
            ".tif": "image/tiff", ".tiff": "image/tiff"}.get(ext, "image/png")
    try:
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
    except Exception as e:
        return json.dumps({"error": f"读取图片失败: {e}"}, ensure_ascii=False)
    prompt = question.strip() or \
        "请识别这张图片里的所有文字和关键信息，紧凑输出（跳过装饰性文字，不重复标题），表格/数据按原格式整理。只输出识别到的内容，不要解释。"
    payload = {
        "model": vision.get("model", "gpt-4o"),
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
            ],
        }],
        "stream": False,
        # 2026-11-02 压测：耗时≈输出字数；无封顶时失控输出会拖到分钟级。正常转写 <1500 字不受影响。
        "max_tokens": 1500,
    }
    headers = {}
    # 局域网服务常无 key：空值不发 Authorization 头（httpx 拒绝空 Bearer）
    if vision.get("key"):
        headers["Authorization"] = f"Bearer {vision['key']}"
    # 重试 1 次（2026-11-02）：瞬时 5xx/超时不该让识图直接失败 —— 图片识别必须可靠走通。
    last_err = None
    for attempt in (1, 2):
        try:
            r = httpx.post(vision["url"].rstrip("/") + "/chat/completions",
                           headers=headers, json=payload, timeout=120)
            if r.status_code == 200:
                text = (r.json()["choices"][0]["message"].get("content") or "").strip()
                if text:
                    return json.dumps({"text": text}, ensure_ascii=False)
                last_err = 'empty content'
            else:
                last_err = f"HTTP {r.status_code}: {r.text[:150]}"
        except Exception as e:
            last_err = str(e)
    return json.dumps({"error": f"识图失败(已重试): {last_err}"}, ensure_ascii=False)


# ── 记忆管理：读写ChipAgent的全局记忆和项目级记忆 ──────────────
# 直接 import ChipAgent backend 的 memory.py / projects.py，薄壳转发。

# @mcp.tool()  已下线(2026-08-28)：记忆由 memos-local-plugin 自动接管
def get_agent_memory() -> str:
    """读取ChipAgent全局记忆。返回用户偏好、常用芯片(含次数)、最近查询历史、用户备注/教训、项目偏好、常用文档、会话摘要。
    在对话开始时调用此工具获取记忆上下文，了解用户的工作习惯和历史。"""
    try:
        from services.agent.memory import get_memory
        mem = get_memory()
        # 精简返回：只给模型需要知道的
        result = {
            "user_prefs": mem.get("user_prefs", {}),
            "frequent_chips": dict(sorted(
                mem.get("frequent_chips", {}).items(),
                key=lambda x: -x[1])[:10]),
            "recent_history": mem.get("history", [])[-5:],
            "notes": mem.get("notes", [])[-10:],
            "project_prefs": mem.get("project_prefs", {}),
            "frequent_docs": dict(sorted(
                mem.get("frequent_docs", {}).items(),
                key=lambda x: -x[1])[:10]),
        }
        return json.dumps(result, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"读取记忆失败: {e}"}, ensure_ascii=False)


# @mcp.tool()  已下线(2026-08-28)：记忆由 memos-local-plugin 自动接管
def record_chip_query(chip: str) -> str:
    """记录一次芯片查询（用户问某个芯片时自动调用）。chip=芯片型号，如 'HL850L'、'IP601'。
    多次查询同一芯片会累计次数，用于统计用户常用芯片。"""
    try:
        from services.agent.memory import record_chip
        record_chip(chip)
        return json.dumps({"ok": True, "chip": chip}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"记录芯片查询失败: {e}"}, ensure_ascii=False)


# @mcp.tool()  已下线(2026-08-28)：记忆由 memos-local-plugin 自动接管
def add_user_preference(key: str, value: str) -> str:
    """记录一条用户偏好（从对话中学到的）。key=偏好类型(如 'report_format','language','work_style')，value=偏好内容。
    只记录用户明确表达过的偏好，不要猜测。"""
    try:
        from services.agent.memory import add_user_pref
        add_user_pref(key, value)
        return json.dumps({"ok": True, "key": key, "value": value}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"保存用户偏好失败: {e}"}, ensure_ascii=False)


# @mcp.tool()  已下线(2026-08-28)：记忆由 memos-local-plugin 自动接管
def add_memory_note(note: str) -> str:
    """追加一条用户备注或工作教训到记忆。note=要记住的内容(如 '用户要求数据拉取必须一次拿全')。
    最多保留30条，新的会挤掉最旧的。"""
    try:
        from services.agent.memory import add_note
        add_note(note)
        return json.dumps({"ok": True, "note": note}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"保存备注失败: {e}"}, ensure_ascii=False)


# @mcp.tool()  已下线(2026-08-28)：记忆由 memos-local-plugin 自动接管
def set_project_preference(project: str, pref: str) -> str:
    """记录项目偏好。project=项目名，pref=偏好内容(如 '优先用表格输出良率')。"""
    try:
        from services.agent.memory import set_project_pref
        set_project_pref(project, pref)
        return json.dumps({"ok": True, "project": project, "pref": pref}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"保存项目偏好失败: {e}"}, ensure_ascii=False)


# @mcp.tool()  已下线(2026-08-28)：记忆由 memos-local-plugin 自动接管
def record_doc_access(doc_name: str) -> str:
    """记录一次文档访问（用户查看某个文档时调用）。doc_name=文档名。
    累计访问次数，用于统计常用文档。"""
    try:
        from services.agent.memory import record_doc
        record_doc(doc_name)
        return json.dumps({"ok": True, "doc": doc_name}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"记录文档访问失败: {e}"}, ensure_ascii=False)


# @mcp.tool()  已下线(2026-08-28)：记忆由 memos-local-plugin 自动接管
def get_project_memory(project: str) -> str:
    """读取项目专属记忆。返回该项目独立的用户偏好、常用芯片、查询历史、备注、项目偏好。
    进入某个项目对话时调用，获取该项目的历史上下文。"""
    try:
        from services.agent.projects import get_project_memory as _gpm
        mem = _gpm(project)
        result = {
            "project": project,
            "user_prefs": mem.get("user_prefs", {}),
            "frequent_chips": dict(sorted(
                mem.get("frequent_chips", {}).items(),
                key=lambda x: -x[1])[:10]),
            "history": mem.get("history", [])[-10:],
            "notes": mem.get("notes", [])[-10:],
            "project_prefs": mem.get("project_prefs", {}),
        }
        return json.dumps(result, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"读取项目记忆失败: {e}"}, ensure_ascii=False)


# @mcp.tool()  已下线(2026-08-28)：记忆由 memos-local-plugin 自动接管
def save_project_memory(project: str, user_prefs: str = "", notes: str = "", project_prefs: str = "") -> str:
    """更新项目专属记忆。传入要更新的字段(JSON字符串)，未传的字段保持不变。
    user_prefs=JSON对象如 '{"report_format":"表格"}'; notes=JSON数组如 '["教训1"]'; project_prefs=JSON字符串。
    只传需要更新的字段即可。"""
    try:
        from services.agent.projects import get_project_memory as _gpm, save_project_memory as _spm
        import json as _json
        mem = _gpm(project)
        if user_prefs:
            prefs = _json.loads(user_prefs)
            mem["user_prefs"].update(prefs)
        if notes:
            new_notes = _json.loads(notes)
            from datetime import datetime
            for n in new_notes:
                mem["notes"].append({"text": n, "ts": datetime.now().isoformat()})
            mem["notes"] = mem["notes"][-30:]
        if project_prefs:
            mem["project_prefs"]["default"] = project_prefs
        _spm(project, mem)
        return json.dumps({"ok": True, "project": project}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"保存项目记忆失败: {e}"}, ensure_ascii=False)


# @mcp.tool()  已下线(2026-08-28)：记忆由 memos-local-plugin 自动接管
def get_all_project_memories() -> str:
    """读取所有项目的记忆概要。未指定具体项目对话时调用，了解用户所有项目的历史上下文。"""
    try:
        from services.agent.projects import get_all_project_memories as _gapm
        all_mem = _gapm()
        # 精简：只返回项目名+常用芯片+偏好
        result = {}
        for name, mem in all_mem.items():
            result[name] = {
                "frequent_chips": dict(sorted(
                    mem.get("frequent_chips", {}).items(),
                    key=lambda x: -x[1])[:5]),
                "user_prefs": mem.get("user_prefs", {}),
                "notes_count": len(mem.get("notes", [])),
            }
        return json.dumps(result, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": f"读取所有项目记忆失败: {e}"}, ensure_ascii=False)


# ── HTTP 应用：挂 MCP 端点 + 鉴权 ─────────────────────────────
session_manager = StreamableHTTPSessionManager(
    app=mcp._mcp_server,
    event_store=None,
    json_response=True,
    stateless=True,
)

@contextlib.asynccontextmanager
async def lifespan(app):
    async with session_manager.run():
        yield

async def auth_check(scope, receive, send):
    """X-Auth header 校验；未配置 token 时放行。"""
    if not AUTH_TOKEN:
        await session_manager.handle_request(scope, receive, send)
        return
    headers = dict(scope.get("headers") or [])
    token = headers.get(b"x-auth", b"").decode()
    if token != AUTH_TOKEN:
        await send({"type": "http.response.start", "status": 401,
                    "headers": [[b"content-type", b"text/plain"]]})
        await send({"type": "http.response.body", "body": b"unauthorized"})
        return
    await session_manager.handle_request(scope, receive, send)

app = Starlette(
    lifespan=lifespan,
    routes=[Mount("/mcp", app=auth_check)],
)


def _apply_tools_enabled():
    """从ChipAgent config.json 读 tools_enabled，禁用的工具从 MCP 桥移除。
    这样 dsh 模型上下文里只出现启用中的工具。"""
    try:
        cfg_path = os.path.join(DATA_DIR, "config.json")
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)
        enabled_map = cfg.get("tools_enabled") or {}
        if not enabled_map:
            return  # 未配置 = 全部启用
        removed = []
        for tool_name, is_enabled in enabled_map.items():
            if not is_enabled:
                try:
                    mcp.remove_tool(tool_name)
                    removed.append(tool_name)
                except Exception:
                    pass  # 工具不存在（MCP桥没注册的），跳过
        if removed:
            logger.info("MCP 桥按 tools_enabled 移除工具: %s", removed)
    except Exception as e:
        logger.warning("读 tools_enabled 失败（全部工具保留）: %s", e)


_apply_tools_enabled()


def _run_stdio() -> None:
    """stdio 模式：由 dsh 的 mcp-client 插件拉起，stdin/stdout 就是传输层。"""
    import sys
    logger.info("ChipAgent MCP 桥接启动: stdio (鉴权:%s)", "开" if AUTH_TOKEN else "关")
    # 预热知识库嵌入模型（后台线程，不阻塞 stdio 握手）
    try:
        from services.agent.knowledge import warmup_async
        warmup_async()
    except Exception:
        pass
    mcp.run(transport="stdio")


if __name__ == "__main__":
    if "--stdio" in sys.argv:
        _run_stdio()
        raise SystemExit(0)
    port = int(os.environ.get("CHIP_MCP_PORT", "8765"))
    logger.info("ChipAgent MCP 桥接启动: http://127.0.0.1:%d/mcp (鉴权:%s)",
                port, "开" if AUTH_TOKEN else "关")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
