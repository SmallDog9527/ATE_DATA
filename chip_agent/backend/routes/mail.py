"""
邮件路由 — 提供 mail.html / tasks.html 页面 + 邮件列表/详情/搜索/任务 CRUD API
数据来源：mail.db（由 DSH mail-source 插件写入）
"""
import os
import json
import time
import sqlite3
from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, FileResponse

router = APIRouter(prefix="/api/mail", tags=["mail"])

# mail.db 路径
_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "data", "mail")
_MAIL_DB = os.path.join(_DATA_DIR, "mail.db")

# 正文按设计不批量入库；详情时用插件自带的 PS 桥实时读 Outlook
_BRIDGE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "..", "..", "plugins", "mail-source", "scripts", "outlook-bridge.ps1")

# IMAP 兜底通道（2026-10-28）：Outlook 不可用时直连邮件服务器，写同一 mail.db
import sys as _sys
_sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def _outlook_detail(entry_id: str):
    """实时从 Outlook 读单封正文。Outlook 未开/桥失败 → None（调用方回退空正文提示）。"""
    import subprocess
    if not os.path.exists(_BRIDGE):
        return None
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", _BRIDGE, "-Mode", "detail", "-EntryId", entry_id],
            capture_output=True, timeout=60)
        data = json.loads(r.stdout.decode("utf-8", errors="replace").strip() or "{}")
        return None if data.get("error") else data
    except Exception:
        return None


def _get_db():
    if not os.path.exists(_MAIL_DB):
        return None
    db = sqlite3.connect(_MAIL_DB)
    db.row_factory = sqlite3.Row
    return db


# ─── Outlook 状态检测 ──────────────────────────────

@router.get("/outlook-status")
async def outlook_status():
    """检测 Outlook 桌面客户端是否在运行"""
    import subprocess
    try:
        # 检查 OUTLOOK.EXE 进程是否存在
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq OUTLOOK.EXE", "/NH"],
            capture_output=True, text=True, timeout=5,
            encoding="utf-8", errors="replace"  # 2026-10-28：中文系统防 GBK 解码崩溃
        )
        if "OUTLOOK.EXE" in result.stdout:
            # 尝试 COM 连接确认已登录
            ps_cmd = (
                'powershell.exe -NoProfile -NonInteractive -Command '
                '"try { $o = New-Object -ComObject Outlook.Application; '
                '$n = $o.GetNamespace(\'MAPI\'); $null = $n.GetDefaultFolder(6).Name; '
                "Write-Output \\'OK\\'; Write-Output @($n.Accounts).Count } catch { Write-Output \\'COM_FAIL\\' }\""
            )
            com_result = subprocess.run(
                ps_cmd, capture_output=True, text=True, timeout=10,
                shell=True, encoding="utf-8", errors="replace"
            )
            if "OK" in com_result.stdout:
                # 2026-10-29：账户数探测——Outlook 装了但首次向导没走完（没配账户）时
                # COM 一切正常但收件箱永远空的。识别出来走 IMAP 兜底，不假报"已连接"。
                accounts = -1
                for ln in com_result.stdout.splitlines():
                    if ln.strip().isdigit():
                        accounts = int(ln.strip())
                        break
                if accounts == 0:
                    return {"available": False, "reason": "no-account",
                            "message": "Outlook 尚未配置邮箱账户（首次设置向导未完成）。在向导中登录一次公司邮箱即可自动同步；暂不便配置的可点工具栏【网页邮箱】"}
                return {"available": True, "message": "Outlook 已连接"}
            else:
                return {"available": False, "message": "Outlook 已启动但未登录，请在 Outlook 中完成登录"}
        else:
            return {"available": False, "message": "Outlook 未启动，请先打开并登录 Outlook 桌面客户端"}
    except Exception as e:
        return {"available": False, "message": f"检测 Outlook 状态失败: {e}"}


# ─── 手动刷新拉取 ──────────────────────────────────

@router.post("/refresh")
async def refresh_mails():
    """触发插件同步（如果插件在运行）+ 返回当前邮件数。"""
    db = _get_db()
    if not db:
        return {"error": "mail.db 不存在：Outlook 未同步过"}
    try:
        count = db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        return {"total": count}
    finally:
        db.close()


# ─── 页面 ──────────────────────────────────────────

_STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "static")


@router.get("/page/mail", response_class=HTMLResponse)
async def mail_page():
    path = os.path.join(_STATIC_DIR, "mail.html")
    if os.path.exists(path):
        # no-store：Electron 渲染层会启发式缓存 /api/* 的 200 响应，
        # 热改 mail.html 后旧页（含旧 CSP）会被 iframe 无限复用 → 图片永远加载不出
        return FileResponse(path, headers={"Cache-Control": "no-store"})
    return HTMLResponse("<h1>mail.html not found</h1>", status_code=404)


@router.get("/page/tasks", response_class=HTMLResponse)
async def tasks_page():
    path = os.path.join(_STATIC_DIR, "tasks.html")
    if os.path.exists(path):
        return FileResponse(path, headers={"Cache-Control": "no-store"})
    return HTMLResponse("<h1>tasks.html not found</h1>", status_code=404)


# ─── 同步状态 ──────────────────────────────────────

@router.get("/briefing/today")
async def briefing_today():
    """今日邮件简报（由 mail-source 插件每天定时生成写入 briefings 表）。

    今天没有就返回最近一期（stale=True），前端据此显示「最近一期」而非空白。
    """
    db = _get_db()
    if not db:
        return {"error": "mail.db 不存在"}
    try:
        today = time.strftime("%Y-%m-%d")
        row = db.execute(
            "SELECT date, content, p0_count, p1_count FROM briefings WHERE date = ? ORDER BY created_at DESC LIMIT 1",
            (today,),
        ).fetchone()
        stale = False
        if not row:
            row = db.execute(
                "SELECT date, content, p0_count, p1_count FROM briefings ORDER BY date DESC, created_at DESC LIMIT 1"
            ).fetchone()
            stale = row is not None
        if not row:
            return {"empty": True}
        return {"date": row["date"], "content": row["content"],
                "p0_count": row["p0_count"], "p1_count": row["p1_count"], "stale": stale}
    finally:
        db.close()


@router.get("/sync-status")
async def sync_status():
    db = _get_db()
    if not db:
        return {"total": 0, "done": 0, "phase": "done"}
    try:
        row = db.execute("SELECT value FROM sync_state WHERE key = 'sync_progress'").fetchone()
        if row:
            progress = json.loads(row["value"])
            if progress.get("phase") != "done":
                return progress
        count = db.execute("SELECT COUNT(*) as c FROM messages").fetchone()["c"]
        return {"total": count, "done": count, "phase": "done"}
    finally:
        db.close()


# ─── 邮件列表 ──────────────────────────────────────

@router.get("/list")
async def mail_list(limit: int = Query(200)):
    db = _get_db()
    if not db:
        return []
    try:
        _ensure_hidden_col(db)
        _ensure_unread_col(db)
        rows = db.execute(
            "SELECT message_id, subject, sender_name, sender_email, received_at, "
            "classification, relevant, COALESCE(unread, 0) AS unread FROM messages "
            "WHERE COALESCE(hidden, 0) = 0 "
            "ORDER BY received_at DESC LIMIT ?",
            (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        db.close()


# ─── 右键管理：改级 / 删除（软删除） ────────────────

def _ensure_hidden_col(db):
    """幂等：messages 表补 hidden 列（0=正常 1=已删除）。插件插入用显式列名，新增列不影响它。"""
    cols = {r[1] for r in db.execute("PRAGMA table_info(messages)").fetchall()}
    if "hidden" not in cols:
        db.execute("ALTER TABLE messages ADD COLUMN hidden INTEGER DEFAULT 0")
        db.commit()


def _ensure_unread_col(db):
    """幂等：messages 表补 unread 列（1=未读 0/NULL=已读/未知）。2026-10-26 未读提醒需求。"""
    cols = {r[1] for r in db.execute("PRAGMA table_info(messages)").fetchall()}
    if "unread" not in cols:
        db.execute("ALTER TABLE messages ADD COLUMN unread INTEGER")
        db.commit()


@router.post("/set-classification")
async def set_classification(request: Request):
    """右键改级：classification 为 P0/P1/P2 时改级；为 'none' 时标记为无关。"""
    data = await request.json()
    message_id = str(data.get("message_id") or "")
    cls = data.get("classification")
    reason = str(data.get("reason") or "手动指定")
    if not message_id:
        return {"error": "缺少 message_id"}
    db = _get_db()
    if not db:
        return {"error": "mail.db 不存在"}
    try:
        _ensure_hidden_col(db)
        if cls in ("P0", "P1", "P2"):
            db.execute(
                "UPDATE messages SET classification = ?, relevant = 1, "
                "classification_reason = ? WHERE message_id = ?",
                (cls, reason, message_id))
        elif cls == "none":
            db.execute(
                "UPDATE messages SET classification = NULL, relevant = 0, "
                "classification_reason = ? WHERE message_id = ?",
                (reason, message_id))
        else:
            return {"error": "无效等级，可用: P0/P1/P2/none"}
        db.commit()
        # 反馈闭环：右键改级同步更新发件人标记，打分漏斗下次直接受益
        db.execute(
            "UPDATE senders SET relevant = ? WHERE email = "
            "(SELECT sender_email FROM messages WHERE message_id = ?)",
            (0 if cls == "none" else 1, message_id))
        db.commit()
        return {"ok": True}
    finally:
        db.close()



# ─── 未读状态（2026-10-26）：标记已读 + 未读摘要 ─────

def _bridge_markread(entry_id: str) -> bool:
    """调桥 markread：PA 直写 UnRead=false（免弹窗路径）。Outlook 没开/失败 → False，本地库照标。"""

    import subprocess
    if not os.path.exists(_BRIDGE) or not entry_id:
        return False
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", _BRIDGE, "-Mode", "markread", "-EntryId", entry_id],
            capture_output=True, timeout=30)
        data = json.loads(r.stdout.decode("utf-8", errors="replace").strip() or "{}")
        return bool(data.get("ok"))
    except Exception:
        return False


@router.post("/mark-read")
async def mark_read(request: Request):
    """邮件页点开未读 → 标记已读。先标本地库（响应快），再走桥同步 Outlook；桥失败不阻断，下一轮 unreadsync 校正。"""

    data = await request.json()
    message_id = str(data.get("message_id") or "")
    if not message_id:
        return {"error": "缺少 message_id"}
    db = _get_db()
    if not db:
        return {"error": "mail.db 不存在"}
    try:
        _ensure_unread_col(db)
        row = db.execute("SELECT entry_id FROM messages WHERE message_id = ?", (message_id,)).fetchone()
        if not row:
            return {"error": "邮件不存在"}
        db.execute("UPDATE messages SET unread = 0 WHERE message_id = ?", (message_id,))
        db.commit()
        entry_id = row["entry_id"] or ""
    finally:
        db.close()
    # 2026-10-26 改：只标本地库，不回写 Outlook（用户要求未读状态不与 Outlook 关联；
    # 在 ChipAgent 看完即视为已读，Outlook 侧不动，快照也不会翻回——见 mail-db.ts）
    _ = entry_id
    return {"ok": True}


@router.post("/mark-unread")
async def mark_unread(request: Request):
    """邮件页右键『标记为未读』：仅本地库（与 mark-read 对称，同样不碰 Outlook）。"""
    data = await request.json()
    message_id = str(data.get("message_id") or "")
    if not message_id:
        return {"error": "缺少 message_id"}
    db = _get_db()
    if not db:
        return {"error": "mail.db 不存在"}
    try:
        _ensure_unread_col(db)
        row = db.execute("SELECT id FROM messages WHERE message_id = ?", (message_id,)).fetchone()
        if not row:
            return {"error": "邮件不存在"}
        db.execute("UPDATE messages SET unread = 1 WHERE message_id = ?", (message_id,))
        db.commit()
    finally:
        db.close()
    return {"ok": True}


@router.get("/unread-summary")
async def unread_summary():
    """今日未读摘要（提醒判定的唯一数据源）：total=未读总数 p01=其中 P0/P1 relevant=其中相关。"""

    def _summary(db):
        _ensure_hidden_col(db)
        _ensure_unread_col(db)
        lt = time.localtime()
        today_start = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
        row = db.execute(
            "SELECT COUNT(*) AS total, "
            "SUM(CASE WHEN classification IN ('P0','P1') THEN 1 ELSE 0 END) AS p01, "
            "SUM(CASE WHEN COALESCE(relevant, 0) = 1 THEN 1 ELSE 0 END) AS relevant "
            "FROM messages WHERE COALESCE(hidden, 0) = 0 AND unread = 1 AND received_at >= ?",
            (today_start,)).fetchone()
        total = row["total"] or 0
        return {"today": time.strftime("%Y-%m-%d"), "total": total,
                "p01": row["p01"] or 0, "relevant": row["relevant"] or 0,
                "has_unread": total > 0}
    db = _get_db()
    if not db:
        return {"today": time.strftime("%Y-%m-%d"), "total": 0, "p01": 0, "relevant": 0, "has_unread": False}
    try:
        return _summary(db)
    finally:
        db.close()


# ─── 发件人评级管理 ────────────────────────────────

@router.get("/senders")
async def senders_list(q: str = Query(""), limit: int = Query(500)):
    """发件人列表：邮件数、当前相关标记、来源（auto_learned=1 表示自动学习）。"""
    db = _get_db()
    if not db:
        return []
    try:
        like = f"%{q}%"
        rows = db.execute(
            "SELECT s.email, s.name, s.relevant, s.auto_learned, s.reason, "
            "COUNT(m.id) AS mail_count "
            "FROM senders s LEFT JOIN messages m ON m.sender_email = s.email "
            "AND COALESCE(m.hidden, 0) = 0 "
            "WHERE (? = '' OR s.email LIKE ? OR IFNULL(s.name, '') LIKE ?) "
            "GROUP BY s.email ORDER BY mail_count DESC LIMIT ?",
            (q, like, like, limit)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        db.close()


@router.post("/senders/rating")
async def senders_rating(request: Request):
    """手动设置发件人评级（覆盖自动学习）。relevant: 1=相关 0=无关 null=清除。"""
    data = await request.json()
    email = str(data.get("email") or "")
    if not email:
        return {"error": "缺少 email"}
    relevant = data.get("relevant")
    if relevant not in (0, 1, None):
        return {"error": "relevant 只能是 1/0/null"}
    db = _get_db()
    if not db:
        return {"error": "mail.db 不存在"}
    try:
        cur = db.execute(
            "UPDATE senders SET relevant = ?, auto_learned = 0 WHERE email = ?",
            (relevant, email))
        db.commit()
        return {"ok": True, "affected": cur.rowcount}
    finally:
        db.close()


@router.post("/delete")
async def delete_mail(request: Request):
    """右键删除：软删除（hidden=1），数据保留在库里可随时找回，列表不再显示。"""
    data = await request.json()
    message_id = str(data.get("message_id") or "")
    if not message_id:
        return {"error": "缺少 message_id"}
    db = _get_db()
    if not db:
        return {"error": "mail.db 不存在"}
    try:
        _ensure_hidden_col(db)
        cur = db.execute(
            "UPDATE messages SET hidden = 1 WHERE message_id = ?", (message_id,))
        db.commit()
        return {"ok": True, "affected": cur.rowcount}
    finally:
        db.close()


# ─── 邮件详情 ──────────────────────────────────────

@router.get("/detail")
async def mail_detail(message_id: str = Query(...)):
    db = _get_db()
    if not db:
        return {"error": "mail.db not found"}
    try:
        try:
            db.execute("ALTER TABLE messages ADD COLUMN html_body TEXT")
            db.commit()
        except Exception:
            pass  # 列已存在
        row = db.execute(
            "SELECT * FROM messages WHERE message_id = ?", (message_id,)
        ).fetchone()
        if not row:
            return {"error": "not found"}
        d = dict(row)
        if d.get("html_body"):
            d["htmlBody"] = d["html_body"]
        d["attachments"] = json.loads(d.get("attachment_names") or "[]")
        # 收件人/抄送：JSON 串解析成列表给前端
        for _k in ("to_recipients", "cc_recipients"):
            try:
                d[_k] = json.loads(d.get(_k) or "[]")
            except Exception:
                d[_k] = []
        if not d.get("body") or not d.get("html_body"):
            # 正文/HTML 版式缺一个 → 实时从 Outlook 补读，并缓存
            live = _outlook_detail(d.get("entry_id") or "")
            if live and (live.get("body") or live.get("htmlBody")):
                if live.get("body"):
                    d["body"] = live["body"]
                d["htmlBody"] = live.get("htmlBody", "")
                try:
                    db.execute("UPDATE messages SET body = ?, html_body = ? WHERE message_id = ?",
                               (d.get("body") or "", d.get("htmlBody") or "", message_id))
                    db.commit()
                except Exception:
                    pass  # 缓存失败不影响本次展示
        return d
    finally:
        db.close()


# ─── 附件下载 ──────────────────────────────────────

@router.get("/attachment")
async def mail_attachment(message_id: str = Query(...), index: int = Query(1),
                          name: str = Query("attachment"), cid: str = Query("")):
    """按索引导出附件；cid= 时按 ContentId 导出正文内嵌图（结果缓存，避免每次看图都启 Outlook）。"""
    import re as _re
    import subprocess
    from fastapi.responses import FileResponse
    from starlette.background import BackgroundTask

    if cid:
        name = cid.split('@')[0] or 'inline'

    db = _get_db()
    if not db:
        return {"error": "mail.db not found"}
    try:
        row = db.execute("SELECT entry_id FROM messages WHERE message_id = ?", (message_id,)).fetchone()
        entry_id = row["entry_id"] if row else ""
    finally:
        db.close()
    if not entry_id or not os.path.exists(_BRIDGE):
        return {"error": "not found"}

    att_dir = os.path.join(_DATA_DIR, "attachments")
    os.makedirs(att_dir, exist_ok=True)
    safe = _re.sub(r'[\\/:*?"<>|]+', "_", os.path.basename(name))[:80] or "attachment"
    key = (_re.sub(r'[^a-zA-Z0-9]', '', cid)[:60] if cid else str(index))
    # message_id 来自邮件的 Message-ID 头（外部可控），必须同样白名单化，
    # 否则 `..\..\` 之类会越出 attachments 目录（该路径随后交给 Outlook 桥接脚本写盘）
    safe_mid = _re.sub(r'[^A-Za-z0-9._@-]+', "_", str(message_id))[:24] or "msg"
    out = os.path.join(att_dir, f"{safe_mid}_{key}_{safe}")
    # 兜底断言：最终路径必须仍在 attachments 目录内
    if os.path.realpath(os.path.dirname(out)) != os.path.realpath(att_dir):
        return {"error": "非法的附件标识"}

    # 内嵌图缓存命中：直接返回，不再走 Outlook
    if cid and os.path.exists(out) and os.path.getsize(out) > 0:
        return FileResponse(out, filename=safe)

    cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
           "-File", _BRIDGE, "-Mode", "attachment", "-EntryId", entry_id, "-OutFile", out]
    cmd += ["-Cid", cid] if cid else ["-AttIndex", str(index)]
    try:
        subprocess.run(cmd, capture_output=True, timeout=120)
        if not os.path.exists(out):
            return {"error": "附件导出失败（Outlook 未打开或附件索引越界）"}
    except Exception as e:
        return {"error": f"附件导出失败: {e}"}

    if cid:
        return FileResponse(out, filename=safe)  # 保留缓存文件
    return FileResponse(out, filename=safe,
                        background=BackgroundTask(lambda: os.path.exists(out) and os.remove(out)))


# ─── 邮件搜索 ──────────────────────────────────────

@router.get("/search")
async def mail_search(q: str = Query(...), limit: int = Query(50)):
    db = _get_db()
    if not db:
        return []
    q = (q or "").strip()
    if not q:
        return []
    try:
        # ① FTS5 全文检索（MATCH 左侧只能是表名，不能用别名）
        try:
            rows = db.execute(
                "SELECT m.message_id, m.subject, m.sender_name, m.sender_email, "
                "m.received_at, m.classification, m.relevant "
                "FROM messages_fts fts JOIN messages m ON m.id = fts.rowid "
                "WHERE messages_fts MATCH ? AND COALESCE(m.hidden, 0) = 0 "
                "ORDER BY m.received_at DESC LIMIT ?",
                (q, limit)
            ).fetchall()
            if rows:
                return [dict(r) for r in rows]
        except Exception:
            pass  # MATCH 语法不合法 → 走 LIKE
        # ② LIKE 兜底：FTS5 默认分词对中文无效，LIKE 才能搜到中文关键词
        like = f"%{q}%"
        rows = db.execute(
            "SELECT message_id, subject, sender_name, sender_email, "
            "received_at, classification, relevant "
            "FROM messages "
            "WHERE COALESCE(hidden, 0) = 0 AND ("
            "subject LIKE ? OR COALESCE(body, '') LIKE ? "
            "OR sender_name LIKE ? OR sender_email LIKE ?) "
            "ORDER BY received_at DESC LIMIT ?",
            (like, like, like, like, limit)
        ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        return [{"error": str(e)}]
    finally:
        db.close()


# ─── 任务 CRUD ─────────────────────────────────────

@router.get("/tasks")
async def list_tasks(status: str = Query(None)):
    db = _get_db()
    if not db:
        return []
    try:
        if status:
            rows = db.execute(
                "SELECT * FROM tasks WHERE status = ? ORDER BY created_at DESC",
                (status,)
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        db.close()


@router.post("/tasks")
async def create_task(request: Request):
    """手动新建任务：{title, priority?, deadline?}，用户自建即视为已确认。"""
    data = await request.json()
    title = str(data.get("title") or "").strip()
    if not title:
        return {"error": "标题不能为空"}
    priority = str(data.get("priority") or "P2")
    if priority not in ("P0", "P1", "P2"):
        priority = "P2"
    deadline = str(data.get("deadline") or "") or None
    db = _get_db()
    if not db:
        return {"error": "mail.db 不存在"}
    try:
        cur = db.execute(
            "INSERT INTO tasks (message_id, title, description, priority, status, deadline, created_at, confirmed_at) "
            "VALUES (NULL, ?, '', ?, 'confirmed', ?, ?, ?)",
            (title, priority, deadline, int(time.time()), int(time.time())))
        db.commit()
        return {"ok": True, "id": cur.lastrowid}
    finally:
        db.close()


@router.post("/tasks/{task_id}/confirm")
async def confirm_task(task_id: int):
    db = _get_db()
    if not db:
        return {"error": "mail.db not found"}
    try:
        db.execute(
            "UPDATE tasks SET status = 'confirmed', confirmed_at = ? WHERE id = ?",
            (int(__import__("time").time()), task_id)
        )
        db.commit()
        return {"ok": True}
    finally:
        db.close()


@router.post("/tasks/{task_id}/done")
async def done_task(task_id: int):
    db = _get_db()
    if not db:
        return {"error": "mail.db not found"}
    try:
        db.execute("UPDATE tasks SET status = 'done' WHERE id = ?", (task_id,))
        db.commit()
        return {"ok": True}
    finally:
        db.close()


@router.post("/tasks/{task_id}/reopen")
async def reopen_task(task_id: int):
    db = _get_db()
    if not db:
        return {"error": "mail.db not found"}
    try:
        db.execute("UPDATE tasks SET status = 'confirmed' WHERE id = ?", (task_id,))
        db.commit()
        return {"ok": True}
    finally:
        db.close()


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: int):
    db = _get_db()
    if not db:
        return {"error": "mail.db not found"}
    try:
        db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        db.commit()
        return {"ok": True}
    finally:
        db.close()
