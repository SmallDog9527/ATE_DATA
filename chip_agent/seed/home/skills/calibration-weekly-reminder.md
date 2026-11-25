---
name: calibration-weekly-reminder
description: 测试机校准每周提醒：距上次校准满5个月的机台每周提醒一次，生成红/绿Excel报告+桌面弹窗（不点不关），回填记录后自动解除
whenToUse: "用户要求：查哪些机台要校准、校准满5个月每周提醒、生成校准提醒报告、注册每周校准检查时"
version: v1
---

# 测试机校准每周提醒（单文件自包含版）

> 本技能不依赖任何外部附件：脚本源码内嵌在文末，**首次使用时由 AI 自动落盘部署**。

## 什么时候用
- 用户问"哪些机台要校准了 / 校准快到期了吗"
- 每周一上午的定时校准检查（或用户要求注册/恢复）
- 用户要生成机台校准状态红/绿 Excel 报告

## 首次部署（一次性，自动完成）
1. 用写文件工具把**文末代码块原文**保存为：
   `D:\ChipAgent\home\skills\scripts\calibration_weekly\calibration_reminder.py`
   （目录不存在会自动创建；若该盘符不可写，改存当前工作区 `calibration_weekly\` 下，后续命令用实际路径）
2. 依赖检查：`python -c "import openpyxl"`，报错则 `pip install openpyxl`（唯一依赖）
3. 试跑：`python D:\ChipAgent\home\skills\scripts\calibration_weekly\calibration_reminder.py`
   —— 输出全机台状态表即部署成功；有机台满 5 个月时会同时生成 Excel 报告并弹桌面弹窗
4. 已部署过则跳过（比对脚本头部注释版本即可）

## 判定规则（勿改口径）
| 项目 | 规则 |
|---|---|
| 校准周期 | 6 个月（到期日 = 上次校准 + 6 个日历月，月末钳位） |
| 提醒条件 | 距上次校准**满 5 个月**（每周提醒一次节奏） |
| 静默条件 | 全部未满 5 个月 → `[SKIP]`，不生成文件、不打扰 |
| 红色标注 | 离到期剩余 ≤ 30 天 |
| 排序 | 红色置顶（剩余天数升序），绿色按 FT 编号升序（上机柜→整机→下机柜） |

监控范围：FT001~FT011（无 FT007；OSAT sheet 不在范围）；分上/下机柜机台各取最后一条校验日期。

## 运行方法
```powershell
python D:\ChipAgent\home\skills\scripts\calibration_weekly\calibration_reminder.py
```
可选参数：`--no-popup`（不弹窗）、`--src <xlsx>` / `--out <xlsx>`（换源表/报告路径）、`--today YYYY-MM-DD`（模拟日期）、`--install-schedule`（注册 Windows 每周一 09:00 计划任务）、`--uninstall-schedule`（取消）。

源表默认 `Z:\MingShun\06_TestLab_Tester_Record\HL-AE-A01-R08_测试机校正记录_2026.xlsx`（跨年后换文件用 `--src` 或改脚本顶部常量）。

## 拿到输出后怎么响应
1. 含 `[SKIP]` / 「本周无需提醒」→ 只回一句"本周校准状态正常，无机台需要提醒"，不贴表、不发文件
2. 有「需要提醒校准的机台」→ 完整转述（机台、位置、上次校准、到期日、剩余天数、校验人），醒目提醒安排校准并**回填源 Excel 对应 sheet 的新记录行**（自检结果、校验结果、校验人、校验日期、温湿度），用 present 把生成的 `机台校准提醒.xlsx` 发给用户；脚本已自动弹桌面弹窗（不点"确定"永不消失），无需重复操作。若有 `mail_create_task` 工具，同时在任务栏建一条校准任务：priority=已逾期或剩≤7天选 P0 否则 P1，deadline=最早到期日
3. 退出码：0 正常（含 SKIP）；1 源文件不存在（提示检查 Z 盘/VPN 或复制到本地用 `--src`）；2 报告被占用（提示关闭后重跑，不要生成替代文件）
4. 回填后下次运行自动读最新日期，提醒自动解除

## 每周自动执行（两种方式）
- **方式 A（推荐，不依赖ChipAgent会话）**：`python <脚本路径> --install-schedule` 注册 Windows 计划任务，每周一 09:00 自动运行（用户登录状态下才弹窗，报告照常生成）
- **方式 B（会话内）**：`schedule_create` 自续期模式 —— 一次性 `at=下周一 09:00`，prompt 里写明执行本 skill 并在处理完后重新注册下周一；会话重启会断链，用户要求恢复时重建

## 常见问题
| 问题 | 处理 |
|---|---|
| Z 盘读不到 | 检查 VPN / 网络驱动器，或把源 Excel 复制到本地用 `--src` |
| 报告写不进去 (exit 2) | 报告被 Excel/WPS 打开中，关闭后重跑 |
| 新增 FT012 等机台 | 编辑脚本顶部 `SHEETS` 列表 |
| 改提醒阈值/周期 | 脚本顶部 `CAL_INTERVAL_MONTHS` / `REMIND_MONTHS` / `RED_DAYS` |

---

## 附：完整脚本源码（部署时原样保存为 calibration_reminder.py）

```python
# -*- coding: utf-8 -*-
"""
测试机校准提醒 · 单文件便携版
功能: 检查校准状态 -> 生成红/绿 Excel 报告 -> 桌面弹窗(不点确定不消失)
依赖: 仅 openpyxl (pip install openpyxl); 弹窗仅 Windows, 无额外依赖
用法: python calibration_reminder.py [--no-popup] [--src xlsx] [--out xlsx]
                                  [--today YYYY-MM-DD] [--install-schedule]
退出码: 0=正常(含SKIP静默); 1=源文件不存在; 2=报告被占用
"""
import calendar
import datetime as dt
import os
import subprocess
import sys
import tempfile

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

# ────────────── 可按需修改的常量 ──────────────
DEFAULT_SRC = r"Z:\MingShun\06_TestLab_Tester_Record\HL-AE-A01-R08_测试机校正记录_2026.xlsx"
DEFAULT_OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "机台校准提醒.xlsx")
SHEETS = ["FT001", "FT002", "FT003", "FT004", "FT005", "FT006",
          "FT008", "FT009", "FT010", "FT011"]
CAL_INTERVAL_MONTHS = 6    # 校准周期上限(月)
REMIND_MONTHS = 5          # 满 5 个月开始提醒
RED_DAYS = 30              # 剩余 <= 30 天标红
TASK_NAME = "CalibrationReminderWeekly"
# ──────────────────────────────────────────────

DATE_FMTS = ["%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%m/%d/%Y",
             "%Y年%m月%d日", "%Y%m%d", "%Y-%m-%d %H:%M:%S"]


def add_months(d, m):
    y = d.year + (d.month - 1 + m) // 12
    mo = (d.month - 1 + m) % 12 + 1
    day = min(d.day, calendar.monthrange(y, mo)[1])
    return dt.date(y, mo, day)


def parse_date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    for f in DATE_FMTS:
        try:
            return dt.datetime.strptime(s, f).date()
        except ValueError:
            pass
    try:
        return dt.date.fromisoformat(s[:10])
    except ValueError:
        return None


def parse_sheet(ws):
    """返回 [(位置, 校验人, 最后校准日期), ...]; 分上/下机柜的机台返回两条。"""
    header = {}
    for c in ws[1]:
        if isinstance(c.value, str) and c.value.strip():
            header.setdefault(c.value.strip(), c.column)
    date_col = None
    for name, col in header.items():
        if "校验日期" in name:
            date_col = col
            break
    if not date_col:
        return []
    name_col = header.get("Tester #") or header.get("Tester Type") or header.get("机台位置")
    person_col = header.get("校验人")

    rows = []
    for r in range(2, ws.max_row + 1):
        d = parse_date(ws.cell(row=r, column=date_col).value)
        if d is None:
            continue
        name = person = ""
        if name_col:
            nv = ws.cell(row=r, column=name_col).value
            name = nv.strip() if isinstance(nv, str) else ""
        if person_col:
            pv = ws.cell(row=r, column=person_col).value
            if isinstance(pv, str):
                person = pv.strip()
            elif pv is not None:
                person = str(pv).strip()
        rows.append((name, person, d))

    if not rows:
        return []
    if any("Upper" in n or "Down" in n for n, _, _ in rows):
        out = []
        for key, label in (("Upper", "上机柜"), ("Down", "下机柜")):
            sub = [x for x in rows if key in x[0]]
            if sub:
                _, person, d = sub[-1]
                out.append((label, person, d))
        return out
    _, person, d = rows[-1]
    return [("整机", person, d)]


def collect_records(src, today):
    if not os.path.exists(src):
        print(f"[ERROR] 找不到源文件: {src}")
        print("      请检查 VPN / 网络驱动器映射, 或用 --src 传本地路径")
        sys.exit(1)
    wb = openpyxl.load_workbook(src, data_only=True)
    records, warns = [], []
    for sheet in SHEETS:
        if sheet not in wb.sheetnames:
            warns.append(f"sheet {sheet} 不存在, 跳过")
            continue
        got = parse_sheet(wb[sheet])
        if not got:
            warns.append(f"sheet {sheet} 未解析到校验日期, 请人工确认")
            continue
        for label, person, d in got:
            deadline = add_months(d, CAL_INTERVAL_MONTHS)
            records.append([sheet, label, person, d, deadline,
                            (deadline - today).days, today >= add_months(d, REMIND_MONTHS)])
    for w in warns:
        print(f"[WARN] {w}")
    return records


def ft_num(name):
    try:
        return int("".join(ch for ch in name if ch.isdigit()))
    except (ValueError, TypeError):
        return 9999


def sort_records(records):
    def key(r):
        ft, label, _p, _d, _dl, left, _rm = r
        position = {"上机柜": 0, "整机": 1, "下机柜": 2}.get(label, 3)
        if left <= RED_DAYS:
            return (0, left, ft_num(ft), position)
        return (1, ft_num(ft), position, 0)
    records.sort(key=key)


def print_report(records, today, src):
    print(f"测试机校准状态检查  ({today} 生成)   源: {src}")
    print(f"{'机台':<8}{'位置':<8}{'上次校准':<12}{'到期日':<12}{'剩余天数':>8}  状态")
    for ft, label, person, d, dl, left, remind in records:
        flag = "!! 需提醒" if remind else "ok"
        print(f"{ft:<8}{label:<8}{str(d):<12}{str(dl):<12}{left:>8}  {flag}")


def save_excel(records, out_path):
    out = openpyxl.Workbook()
    ws = out.active
    ws.title = "校准提醒"
    ws.append(["机台", "位置", "校验人", "上次校准日期",
               f"校准到期日(+{CAL_INTERVAL_MONTHS}个月)", "离校准还需要(天)", "状态"])
    red_fill = PatternFill("solid", fgColor="FFC7CE")
    red_font = Font(color="9C0006", bold=True)
    green_fill = PatternFill("solid", fgColor="C6EFCE")
    green_font = Font(color="006100")
    center = Alignment(horizontal="center", vertical="center")
    for ft, label, person, d, dl, left, remind in records:
        row_idx = ws.max_row + 1
        status = ("已超期, 立即校准!" if left < 0 else
                  f"需校准(满{REMIND_MONTHS}个月)" if remind else "正常")
        ws.append([ft, label, person or "-", str(d), str(dl), left, status])
        fill, font = (red_fill, red_font) if left <= RED_DAYS else (green_fill, green_font)
        for col in range(1, 8):
            cell = ws.cell(row=row_idx, column=col)
            cell.fill, cell.font, cell.alignment = fill, font, center
    for i, w in enumerate([10, 10, 12, 14, 20, 16, 20], 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
    try:
        out.save(out_path)
    except PermissionError:
        print(f"\n[ERROR] 无法写入 {out_path}: 文件正被打开/预览占用, 请关闭后重试")
        sys.exit(2)
    print(f"\n[OK] 报告已生成: {out_path}")


def _popup_child(path):
    """子进程入口: 弹一个 MessageBox, 不点确定永不返回。"""
    import ctypes
    with open(path, encoding="utf-8") as f:
        text = f.read()
    title, _, body = text.partition("\n")
    ctypes.windll.user32.MessageBoxW(None, body, title, 0x30 | 0x40000)


def show_popup(title, body):
    """脱离主进程弹桌面窗: 父进程退出也不影响, 直到用户点确定。"""
    if os.name != "nt":
        try:
            subprocess.Popen(["notify-send", title, body])
        except OSError:
            pass
        return
    f = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
    f.write(title + "\n" + body)
    f.close()
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "--popup-child", f.name],
                     creationflags=0x8 | 0x200, close_fds=True)


def install_schedule():
    exe = sys.executable
    pydir = os.path.dirname(exe)
    pythonw = os.path.join(pydir, "pythonw.exe")
    runner = pythonw if os.path.exists(pythonw) else exe
    script = os.path.abspath(__file__)
    cmd = ["schtasks", "/Create", "/TN", TASK_NAME, "/F",
           "/TR", f'"{runner}" "{script}"',
           "/SC", "WEEKLY", "/D", "MON", "/ST", "09:00"]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="gbk", errors="replace")
    print(r.stdout or r.stderr)
    if r.returncode == 0:
        print(f"[OK] 已注册计划任务 {TASK_NAME}: 每周一 09:00 自动运行")
        print("     注意: 需登录状态下运行才有桌面弹窗")
    else:
        print(f"[ERROR] 注册失败, exit={r.returncode}")


def uninstall_schedule():
    r = subprocess.run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
                       capture_output=True, text=True, encoding="gbk", errors="replace")
    print(r.stdout or r.stderr)


def main():
    if "--popup-child" in sys.argv:
        _popup_child(sys.argv[sys.argv.index("--popup-child") + 1])
        return
    if "--install-schedule" in sys.argv:
        install_schedule()
        return
    if "--uninstall-schedule" in sys.argv:
        uninstall_schedule()
        return

    args = sys.argv[1:]
    src = out_path = None
    today = dt.date.today()
    popup = "--no-popup" not in args
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--src":
            src = args[i + 1]; i += 2
        elif a == "--out":
            out_path = args[i + 1]; i += 2
        elif a.startswith("--src="):
            src = a.split("=", 1)[1]; i += 1
        elif a.startswith("--out="):
            out_path = a.split("=", 1)[1]; i += 1
        elif a == "--today":
            today = parse_date(args[i + 1]) or today; i += 2
        elif a.startswith("--today="):
            today = parse_date(a.split("=", 1)[1]) or today; i += 1
        elif a.startswith("--"):
            i += 1
        else:
            if src is None:
                src = a
            elif out_path is None:
                out_path = a
            i += 1
    src = src or DEFAULT_SRC
    out_path = out_path or DEFAULT_OUT

    records = collect_records(src, today)
    if not records:
        print("[WARN] 没有解析到任何机台记录, 请检查源表")
        return
    sort_records(records)
    print_report(records, today, src)

    reminds = [r for r in records if r[6]]
    print()
    if not reminds:
        print("本周无需提醒: 所有机台距上次校准均未满5个月")
        print("[SKIP] 未生成报告文件")
        return

    lines = []
    print("需要提醒校准的机台:")
    for ft, label, person, d, dl, left, remind in reminds:
        overdue = f"已超期 {-left} 天!" if left < 0 else f"剩 {left} 天"
        who = f" (校验人 {person})" if person else ""
        print(f"  - {ft} {label}: 上次校准 {d}, 到期 {dl}, {overdue}{who}")
        mark = "🔴" if left <= RED_DAYS else "🟡"
        lines.append(f"{mark} {ft} {label}: 上次校准 {d} → 到期 {dl}, {overdue}")
    print("请安排校准, 并在校准完成后回填源 Excel 对应 sheet 的新记录行")
    print(f"(自检/校验结果、校验结果、校验人、校验日期、温湿度), 文件: {src}")
    print("回填后下次运行自动读取最新日期, 提醒自动解除。")

    save_excel(records, out_path)

    if popup:
        n = len(reminds)
        title = f"🔔 测试机校准提醒（{n} 个机位需要安排校准）"
        body = "\n".join(lines) + "\n\n请安排校准；完成后回填源 Excel 对应 sheet 新记录行\n" \
               f"（自检/校验结果、校验结果、校验人、校验日期、温湿度）\n详细报告: {out_path}"
        show_popup(title, body)


if __name__ == "__main__":
    main()
```
