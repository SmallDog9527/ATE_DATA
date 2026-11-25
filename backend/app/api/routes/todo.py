"""To-Do List tool API (日常待办清单), ported from the WORK_AI task-board server.

Per-user boards (Scheme A):

- Every account owns an isolated board under ``backend/data/todo/<username>/``
  containing ``task-ledger.json``, ``任务清单.md`` and ``products.json``.
- ``user`` / ``eng`` accounts can only read and write their own board; the
  backend enforces this via the access token, so requests cannot be spoofed.
- ``admin`` accounts may pass ``?owner=<username>`` on any endpoint to view or
  edit another user's board, and can list available boards via ``GET /owners``.
- ``task-ledger.json`` is the machine source of truth; ``任务清单.md`` is
  regenerated after every change and can be merged back through ``from-md``.
"""

import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.user import User

router = APIRouter(prefix="/todo", tags=["todo"])

# Base data directory: override via TODO_DATA_DIR env var, otherwise backend/data/todo.
# Each user gets an isolated subdirectory named after the (sanitized) username.
_DATA_DIR = Path(
    os.environ.get("TODO_DATA_DIR")
    or (Path(__file__).resolve().parents[3] / "data" / "todo")
)

# Serialize writes per owner: the ledger write also regenerates the markdown file
_LOCKS_GUARD = threading.Lock()
_LOCKS: Dict[str, threading.Lock] = {}

_STATUSES = ["待办", "进行中", "已完成", "阻塞"]
_DEFAULT_SOURCES = ["微信", "邮件", "企业微信"]


def _now_utc() -> str:
    """UTC timestamp formatted as YYYY-MM-DDTHH:MM:SS (same as JS toISOString)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _esc(value: Any) -> str:
    return "" if value is None else str(value)


def _read_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _read_text(path: Path) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- owner dirs

def _sanitize_owner(owner: str) -> str:
    """Make a username safe to use as a single directory name (no separators)."""
    name = re.sub(r"[^\w\-.]", "_", str(owner or "").strip())
    if not name or name in (".", ".."):
        raise HTTPException(status_code=400, detail="Invalid owner name")
    return name


def _owner_dir(owner: str) -> Path:
    return _DATA_DIR / _sanitize_owner(owner)


def _get_lock(owner: str) -> threading.Lock():
    key = _sanitize_owner(owner)
    with _LOCKS_GUARD:
        if key not in _LOCKS:
            _LOCKS[key] = threading.Lock()
        return _LOCKS[key]


def _resolve_owner(current_user: User, owner: Optional[str]) -> str:
    """Resolve the effective board owner.

    Non-admin users are locked to their own board even when passing ?owner=,
    while admins may operate on any user's board.
    """
    if owner and owner != current_user.username:
        if current_user.role != "admin":
            raise HTTPException(
                status_code=403,
                detail="Only admin can view another user's board",
            )
        return owner
    return current_user.username


# ---------------------------------------------------------------- ledger io

def _seed_ledger() -> Dict[str, Any]:
    return {
        "version": 1,
        "updatedAt": None,
        "meta": {"lastIngest": {}},
        "sources": list(_DEFAULT_SOURCES),
        "tasks": [],
    }


def _ensure_ledger(owner: str) -> Dict[str, Any]:
    """Load the ledger, creating/normalizing it when missing or malformed."""
    ledger_path = _owner_dir(owner) / "task-ledger.json"
    if not ledger_path.exists():
        data = _seed_ledger()
        _write_json(ledger_path, data)
        return data
    try:
        data = _read_json(ledger_path)
        data["meta"] = data.get("meta") or {}
        # Legacy layout compatibility: lastIngest used to live at top level
        last_ingest = data["meta"].get("lastIngest") or {}
        if not last_ingest and data.get("lastIngest"):
            last_ingest = data["lastIngest"]
        data["meta"]["lastIngest"] = last_ingest or {}
        data["tasks"] = data["tasks"] if isinstance(data.get("tasks"), list) else []
        # Legacy records may lack the children array
        for task in data["tasks"]:
            if not isinstance(task.get("children"), list):
                task["children"] = []
        return data
    except Exception:
        return _seed_ledger()


def _save_ledger(owner: str, state: Dict[str, Any]) -> Dict[str, Any]:
    state["updatedAt"] = _now_utc()
    _write_json(_owner_dir(owner) / "task-ledger.json", state)
    _generate_markdown(owner, state)
    return state


# --------------------------------------------------- markdown generation

def _status_box(status: str) -> str:
    return "[x]" if status == "已完成" else "[ ]"


def _task_tag(task: Dict[str, Any]) -> str:
    # Hidden marker: id | c:font color | done:finish date | p:product model
    return (
        f"<!--{_esc(task.get('id'))}"
        f"|c:{_esc(task.get('color') or '')}"
        f"|done:{_esc(task.get('doneAt') or '')}"
        f"|p:{_esc(task.get('product') or '')}-->"
    )


def _child_tag(child: Dict[str, Any]) -> str:
    # Hidden marker: done:finish date | u:urgent flag | ct:creation date
    return (
        f"<!--done:{_esc(child.get('doneAt') or '')}"
        f"|u:{'1' if child.get('urgent') else '0'}"
        f"|ct:{_esc(child.get('createdAt') or '')}-->"
    )


_TAG_KEYS = ("c", "done", "p", "u", "ct")


def _parse_tag(rest: str) -> Dict[str, str]:
    """Parse the hidden ``key:value`` marker; the first plain segment is the id."""
    out = {"id": "", "c": "", "done": "", "p": "", "u": "", "ct": ""}
    match = re.search(r"<!--([^>]*)-->", _esc(rest))
    if not match:
        return out
    for idx, part in enumerate(match.group(1).split("|")):
        piece = part.strip()
        if not piece:
            continue
        if idx == 0 and ":" not in piece:
            out["id"] = piece
            continue
        pos = piece.find(":")
        if pos < 0:
            continue
        key = piece[:pos].strip()
        if key in _TAG_KEYS:
            out[key] = piece[pos + 1:].strip()
    return out


def _generate_markdown(owner: str, state: Dict[str, Any]) -> None:
    now = datetime.now()
    lines: List[str] = []
    lines.append("# 任务清单（待办汇总）")
    lines.append("")
    lines.append("> 本文件由「日常工作清单」界面自动生成并同步。")
    lines.append("> 机器存储用 `task-ledger.json`；**本文件是最底层的可读清单**，可直接编辑，改完在界面点「从 md 回灌」即可同步回去。")
    lines.append("> 行尾的 `<!-- -->` 是隐藏标记，记录编号/颜色/完成时间，请勿删除。")
    lines.append("")
    lines.append("## 状态说明")
    lines.append("- 状态：`待办` / `进行中` / `已完成` / `阻塞`")
    lines.append("- 优先级：`高` / `中` / `低`")
    lines.append("- 行格式：`编号. [ ] **任务** `优先级` · 状态 · 截止 YYYY-MM-DD`")
    lines.append("- 任务按产品型号分组（`### 型号` 为组头），任务名统一 `型号 - 内容`，组内编号 1、2、3")
    lines.append("- 直接改组头的型号名，回灌后会把该组所有任务一起改到新型号下")
    lines.append("")
    lines.append("## 渠道覆盖检查")
    lines.append("| 渠道 | 最近汇总 | 状态 |")
    lines.append("|------|----------|------|")
    ingest = (state.get("meta") or {}).get("lastIngest") or {}
    sources = list(state.get("sources") or []) or list(_DEFAULT_SOURCES)
    for key in list(ingest.keys()):
        if key not in sources:
            sources.append(key)
    for source in sources:
        stamp = ingest.get(source)
        shown = stamp.replace("T", " ").replace("Z", "") if stamp else None
        lines.append(f"| {source} | {shown if shown else '未汇总'} | {'✅' if stamp else '⚠️'} |")
    lines.append("")

    tasks = state.get("tasks") or []

    overdue = []
    for idx, task in enumerate(tasks):
        due = task.get("due")
        if not due or task.get("status") == "已完成":
            continue
        try:
            due_dt = datetime.strptime(str(due), "%Y-%m-%d")
        except ValueError:
            continue
        if due_dt < now:
            overdue.append({"num": idx + 1, "task": task, "due": due_dt})

    def render_item(num: int, task: Dict[str, Any]) -> None:
        text = _esc(task.get("text") or task.get("title") or "(空)")
        line = f"{num}. {_status_box(task.get('status', ''))} **{text}**"
        line += f"  `{_esc(task.get('priority') or '中')}` · {_esc(task.get('status') or '待办')}"
        if task.get("due"):
            line += f" · 截止 {_esc(task['due'])}"
        # Skip the product suffix when the title already starts with it
        txt = str(task.get("text") or task.get("title") or "")
        product = task.get("product") or ""
        if product and not txt.lower().startswith(str(product).lower()):
            line += f" · 型号 {_esc(product)}"
        line += f" {_task_tag(task)}"
        lines.append(line)
        if task.get("note"):
            lines.append(f"   - 备注: {_esc(task['note'])}")
        children = task.get("children") or []
        if children:
            letters = "abcdefghijklmnopqrstuvwxyz"
            for ci, child in enumerate(children):
                letter = letters[ci] if ci < 26 else str(ci + 1)
                flag = "（紧急）" if child.get("urgent") else ""
                box = _status_box(child.get("status") or "待办")
                lines.append(f"   - {letter}) {box} {_esc(child['text'])}{flag} {_child_tag(child)}")

    # Group by product model, numbered 1/2/3 inside each group (same as the UI)
    order: List[str] = []
    gmap: Dict[str, List[Dict[str, Any]]] = {}
    for task in tasks:
        key = task.get("product") or ""
        if key not in gmap:
            gmap[key] = []
            order.append(key)
        gmap[key].append(task)
    keys = [k for k in order if k]
    if "" in order:
        keys.append("")

    lines.append("## 全部任务")
    if not tasks:
        lines.append("_暂无任务。_")
    for key in keys:
        lines.append(f"### {key or '未指定型号'}")
        for i, task in enumerate(gmap[key]):
            render_item(i + 1, task)
        lines.append("")
    lines.append("## 逾期 / 风险")
    if not overdue:
        lines.append("_暂无逾期任务。_")
    for item in overdue:
        task = item["task"]
        days = (now - item["due"]).days
        prefix = f"{_esc(task['product'])} · " if task.get("product") else ""
        lines.append(
            f"- ⚠️ {prefix}{item['num']}. **{_esc(task.get('text') or task.get('title'))}** "
            f"已逾期 {days} 天（截止 {_esc(task.get('due'))}）"
        )
    lines.append("")
    lines.append("---")
    lines.append(f"_最近更新：{state.get('updatedAt') or '—'}_")

    _write_text(_owner_dir(owner) / "任务清单.md", "\n".join(lines))


# ------------------------------------------------------- markdown parsing

_RE_GROUP = re.compile(r"^###\s+(.+?)\s*$")
_RE_TASK = re.compile(r"^(\d+)\.\s*\[([ xX])\]\s*\*\*(.+?)\*\*(.*)$")
_RE_PRIO = re.compile(r"`([^`]+)`")
_RE_STATUS = re.compile(r"·\s*(待办|进行中|已完成|阻塞)\s*·")
_RE_DUE = re.compile(r"截止\s*(\d{4}-\d{2}-\d{2})")
_RE_PRODUCT_INLINE = re.compile(r"型号\s*([^\s`|]+)")
_RE_CHILD = re.compile(r"^\s+-\s+([a-z]|\d+)\)\s*\[([ xX])\]\s*(.*)$")
_RE_NOTE = re.compile(r"^\s+-\s+备注[:：]\s*(.*)$")


def _parse_markdown(md_text: str) -> List[Dict[str, Any]]:
    rows = re.split(r"\r?\n", str(md_text or ""))
    out: List[Dict[str, Any]] = []
    current: Dict[str, Any] = None  # type: ignore[assignment]
    group = ""
    has_group = False

    for raw in rows:
        group_match = _RE_GROUP.match(raw)
        if group_match:
            has_group = True
            name = group_match.group(1).strip()
            group = "" if name == "未指定型号" else name
            current = None  # type: ignore[assignment]
            continue
        task_match = _RE_TASK.match(raw)
        if task_match:
            num_str, box, text, rest = task_match.groups()
            tag = _parse_tag(rest)
            prio_match = _RE_PRIO.search(rest)
            status = None
            status_match = _RE_STATUS.search(rest)
            if status_match:
                status = status_match.group(1)
            if not status:
                status = "已完成" if box.lower() == "x" else "待办"
            due_match = _RE_DUE.search(rest)
            product_match = _RE_PRODUCT_INLINE.search(rest)
            current = {
                "num": int(num_str),
                "id": tag["id"],
                "text": text.strip(),
                "status": status,
                "priority": prio_match.group(1).strip() if prio_match else "中",
                "due": due_match.group(1) if due_match else "",
                "color": tag["c"],
                "doneAt": tag["done"],
                # Group header wins: editing a "### model" line moves the whole group
                "product": group or tag["p"] or (product_match.group(1) if product_match else ""),
                "note": "",
                "source": "md 回灌",
                "children": [],
            }
            if current["priority"] not in ("高", "中", "低"):
                current["priority"] = "中"
            if current["color"] == "#000000":
                current["color"] = ""
            out.append(current)
            continue
        if current is None:
            continue
        child_match = _RE_CHILD.match(raw)
        if child_match:
            body = child_match.group(3)
            tag = _parse_tag(body)
            ctext = re.sub(r"<!--.*?-->", "", body).replace("（紧急）", "").strip()
            current["children"].append({
                "text": ctext,
                "status": "已完成" if child_match.group(2).lower() == "x" else "待办",
                "doneAt": tag["done"],
                "createdAt": tag["ct"],
                "urgent": tag["u"] == "1",
            })
            continue
        note_match = _RE_NOTE.match(raw)
        if note_match:
            current["note"] = note_match.group(1).strip()
            continue

    # Grouped format keeps file order; legacy flat format sorts by number
    if not has_group:
        out.sort(key=lambda t: t["num"])
    # Fill missing ids based on the highest existing T-xxx number
    max_num = 0
    for task in out:
        match = re.match(r"^T-(\d+)$", task.get("id") or "")
        if match:
            max_num = max(max_num, int(match.group(1)))
    for task in out:
        if not task["id"]:
            max_num += 1
            task["id"] = f"T-{max_num:03d}"
    return out


# --------------------------------------------------------------- products

def _seed_products() -> Dict[str, Any]:
    return {"version": 1, "updatedAt": None, "products": []}


def _ensure_products(owner: str) -> Dict[str, Any]:
    products_path = _owner_dir(owner) / "products.json"
    if not products_path.exists():
        data = _seed_products()
        _write_json(products_path, data)
        return data
    try:
        data = _read_json(products_path)
        data["products"] = data["products"] if isinstance(data.get("products"), list) else []
        return data
    except Exception:
        return _seed_products()


def _save_products(owner: str, items: List[Dict[str, Any]]) -> Dict[str, Any]:
    data = {
        "version": 1,
        "updatedAt": _now_utc(),
        "products": items if isinstance(items, list) else [],
    }
    _write_json(_owner_dir(owner) / "products.json", data)
    return data


# --------------------------------------------------------------- endpoints

@router.get("/owners")
async def list_owners(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Any:
    """List board owners visible to an admin (all accounts + existing dirs)."""
    names = set()
    for (name,) in db.query(User.username).all():
        if name:
            names.add(name)
    if _DATA_DIR.exists():
        for child in _DATA_DIR.iterdir():
            if child.is_dir() and child.name not in (".", ".."):
                names.add(child.name)
    return {"ok": True, "owners": sorted(names), "me": current_user.username}


@router.get("/state")
async def get_state(
    owner: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    return _ensure_ledger(_resolve_owner(current_user, owner))


@router.post("/state")
async def save_state(
    payload: Dict[str, Any] = Body(...),
    owner: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
) -> Any:
    board = _resolve_owner(current_user, owner)
    tasks = payload.get("tasks")
    if not isinstance(tasks, list):
        return JSONResponse(status_code=400, content={"ok": False, "error": "invalid payload"})
    try:
        with _get_lock(board):
            state = _ensure_ledger(board)
            state["tasks"] = tasks
            state["meta"] = payload.get("meta") or state.get("meta") or {"lastIngest": {}}
            state["sources"] = payload.get("sources") or state.get("sources")
            _save_ledger(board, state)
        return {"ok": True, "updatedAt": state.get("updatedAt")}
    except HTTPException:
        raise
    except Exception as exc:
        return JSONResponse(status_code=500, content={"ok": False, "error": str(exc)})


@router.post("/from-md")
async def from_md(
    owner: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
) -> Any:
    board = _resolve_owner(current_user, owner)
    md_path = _owner_dir(board) / "任务清单.md"
    try:
        if not md_path.exists():
            return JSONResponse(status_code=400, content={"ok": False, "error": "任务清单.md 不存在"})
        with _get_lock(board):
            parsed = _parse_markdown(_read_text(md_path))
            state = _ensure_ledger(board)
            by_id = {t["id"]: t for t in state["tasks"] if t.get("id")}
            merged = []
            for item in parsed:
                old = by_id.get(item["id"])
                if not old:
                    merged.append(item)
                    continue
                record = dict(old)
                record.update({
                    "id": item["id"],
                    "text": item["text"],
                    "title": item["text"],
                    "status": item["status"],
                    "priority": item["priority"],
                    "due": item["due"],
                    "color": item["color"] or old.get("color") or "",
                    "product": item["product"] or old.get("product") or "",
                    "note": item["note"],
                    "doneAt": item["doneAt"],
                    "children": item["children"] if item["children"] else old.get("children") or [],
                })
                merged.append(record)
            state["tasks"] = merged
            _save_ledger(board, state)
        return {"ok": True, "count": len(merged)}
    except HTTPException:
        raise
    except Exception as exc:
        return JSONResponse(status_code=400, content={"ok": False, "error": str(exc)})


@router.get("/products")
async def get_products(
    owner: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    return _ensure_products(_resolve_owner(current_user, owner))


@router.post("/products")
async def save_products(
    payload: Dict[str, Any] = Body(...),
    owner: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
) -> Any:
    board = _resolve_owner(current_user, owner)
    incoming = payload.get("products")
    items = incoming if isinstance(incoming, list) else []
    try:
        with _get_lock(board):
            cleaned = []
            for i, item in enumerate(items):
                if not isinstance(item, dict):
                    item = {}
                cleaned.append({
                    "id": str(item.get("id") or f"P-{i + 1:03d}"),
                    "short": str(item.get("short") or "").strip(),
                    "full": str(item.get("full") or "").strip(),
                    "note": str(item.get("note") or "").strip(),
                })
            cleaned = [p for p in cleaned if p["full"]]
            data = _save_products(board, cleaned)
        return {"ok": True, "count": len(data["products"])}
    except HTTPException:
        raise
    except Exception as exc:
        return JSONResponse(status_code=500, content={"ok": False, "error": str(exc)})
