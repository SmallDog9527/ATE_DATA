# -*- coding: utf-8 -*-
"""skill_market.py — 技能广场：NAS 技能库的列出/安装/卸载。

索引源 = NAS 发布目录下的 skills/ 子目录（放 .md 即上架）。
安装 = 拷到 HOME_DIR/skills/；卸载 = 删该文件。改动后需重启 dsh 生效。
"""
import os
import re
import shutil
import logging

from runtime_config import HOME_DIR, INSTALL_ROOT

logger = logging.getLogger(__name__)

# 本机技能安装目录（dsh DSH_HOME/skills，用户级）
LOCAL_SKILLS_DIR = HOME_DIR / "skills"

_DEFAULT_SOURCE = r"\\192.168.1.111\Tester\Chipagent"


def _market_root() -> str:
    """市场根 = 更新源的 skills/ 子目录；读不到 update-config.json 就用默认 NAS。"""
    cfg_path = INSTALL_ROOT / "data" / "update-config.json"
    source = _DEFAULT_SOURCE
    try:
        import json
        cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
        s = str(cfg.get("source") or "").strip()
        if s:
            source = s
    except Exception:
        pass
    return os.path.join(source, "skills")


_FRONT = re.compile(r"^(\w+):\s*(.+)$")


def _parse_meta(path: str) -> dict:
    """读 .md 首个 frontmatter 块，取 name/description/whenToUse/version。"""
    meta = {}
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            lines = f.read(4096).splitlines()
    except Exception:
        return meta
    if not lines or lines[0].strip() != "---":
        return meta
    for line in lines[1:]:
        line = line.rstrip()
        if line.strip() == "---":
            break
        m = _FRONT.match(line.strip())
        if m and m.group(1) in ("name", "description", "whenToUse", "version"):
            meta[m.group(1)] = m.group(2).strip().strip('"')
    return meta


def list_installed() -> list:
    """本机已装技能（HOME_DIR/skills/*.md）：文件名（去 .md）→ 状态。"""
    result = []
    try:
        for fname in sorted(os.listdir(LOCAL_SKILLS_DIR)):
            if fname.endswith(".md") and not fname.startswith("_"):
                meta = _parse_meta(str(LOCAL_SKILLS_DIR / fname))
                result.append({
                    "file": fname,
                    "name": meta.get("name") or fname[:-3],
                    "desc": meta.get("description", ""),
                    "version": meta.get("version", ""),
                })
    except Exception:
        pass
    return result


def list_market() -> dict:
    """NAS 市场：每个 .md 一条 + installed/hasUpdate 状态。

    hasUpdate 判定：同名技能已装，且 NAS 版本号 ≠ 本机版本号（都空视为相同）。
    """
    root = _market_root()
    items, error = [], ""
    try:
        fnames = sorted(os.listdir(root))
    except Exception as exc:
        fnames, error = [], f"无法访问技能库目录 {root}（{exc}）"
    installed = {s["name"]: s for s in list_installed()}
    for fname in fnames:
        if not fname.endswith(".md") or fname.startswith("_"):
            continue
        path = os.path.join(root, fname)
        meta = _parse_meta(path)
        name = meta.get("name") or fname[:-3]
        inst = installed.get(name)
        ver = meta.get("version", "")
        items.append({
            "file": fname,
            "name": name,
            "desc": meta.get("description", ""),
            "whenToUse": meta.get("whenToUse", ""),
            "version": ver,
            "sizeKb": round(os.path.getsize(path) / 1024, 1),
            "installed": inst is not None,
            "installedVersion": (inst or {}).get("version", ""),
            "hasUpdate": (inst is not None and inst.get("version", "") != ver),
        })
    return {"source": root, "items": items, "error": error}


def install(file: str) -> dict:
    """从 NAS 拷一个技能 .md 到 HOME_DIR/skills/。"""
    root = _market_root()
    if not re.fullmatch(r"[\w.\-\u4e00-\u9fff ]+", file) or ".." in file:
        return {"ok": False, "error": "非法文件名"}
    src = os.path.join(root, file)
    if not os.path.isfile(src):
        return {"ok": False, "error": f"市场里没有 {file}"}
    os.makedirs(LOCAL_SKILLS_DIR, exist_ok=True)
    shutil.copyfile(src, LOCAL_SKILLS_DIR / file)
    return {"ok": True, "file": file}


def uninstall(file: str) -> dict:
    """删本机技能 .md。只允许删 HOME_DIR/skills/ 里的文件。"""
    if not re.fullmatch(r"[\w.\-\u4e00-\u9fff ]+", file) or ".." in file:
        return {"ok": False, "error": "非法文件名"}
    target = LOCAL_SKILLS_DIR / file
    if not os.path.isfile(target):
        return {"ok": False, "error": f"本机没有装 {file}"}
    os.remove(target)
    return {"ok": True, "file": file}
