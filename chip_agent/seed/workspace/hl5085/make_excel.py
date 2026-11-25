# -*- coding: utf-8 -*-
"""HL5085 ProbeCard 分 Site Mean 统计表生成
数据源: ATE PostgreSQL (chip_data), 程序 V10/V09, die_count>3000, 每卡最近3片 wafer
"""
import json
from collections import OrderedDict
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

PARAMS = ["RDS_ON_CC1", "RDS_ON_CC2", "RDS_ON_VCONN1",
          "RDS_ON_VCONN2", "RON_10_SBU1", "RON_10_SBU2"]

d = json.load(open('/app/workspace/hl5085/raw_stats.json'))
rows = d['rows']

# ---------- 整理数据 ----------
# mean_map[(card, wafer)][param][site] = mean
# meta[(card, wafer)] = {program, test_date, die_count, mp_tester}
mean_map, meta = {}, {}
for r in rows:
    card = r['probecard'] if r['probecard'] else 'UNKNOWN'
    key = (card, r['wafer_id'])
    mean_map.setdefault(key, {}).setdefault(r['item_name'], {})[r['site']] = r['mean']
    meta[key] = {'program': r['program'].replace('.pgs', ''),
                 'test_date': r['test_date'], 'die_count': r['die_count'],
                 'mp_tester': r['mp_tester'] or ''}

def card_sort_key(card):
    if card == 'UNKNOWN':
        return ('zz', card)
    return ('', card)

# 卡片 -> wafer 列表（按测试日期倒序=最近在前）
cards = OrderedDict()
for (card, wafer) in sorted(mean_map, key=lambda k: (card_sort_key(k[0]), k[0], meta[k]['test_date']), reverse=False):
    pass
# 重新按卡分组并按日期倒序排 wafer
tmp = {}
for (card, wafer), m in meta.items():
    tmp.setdefault(card, []).append((m['test_date'], wafer))
for card in sorted(tmp, key=card_sort_key):
    wafers = sorted(tmp[card], key=lambda x: x[0], reverse=True)
    cards[card] = [w for _, w in wafers]

# ---------- 样式 ----------
HDR_FILL = PatternFill('solid', fgColor='1F4E79')
HDR_FONT = Font(bold=True, color='FFFFFF', size=11)
CARD_FILL = PatternFill('solid', fgColor='DDEBF7')
WAFER_FILL = PatternFill('solid', fgColor='F2F2F2')
THIN = Side(style='thin', color='999999')
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
CENTER = Alignment(horizontal='center', vertical='center')

wb = Workbook()

# ---------- Sheet1: 明细表（每 wafer 每参数一行，4 个 Site 的 Mean） ----------
ws = wb.active
ws.title = "分Site Mean明细"
headers = ["ProbeCard", "程序", "Wafer ID", "测试日期", "机台",
           "Die Count", "参数", "Site1 Mean", "Site2 Mean", "Site3 Mean", "Site4 Mean"]
ws.append(headers)
for c in range(1, len(headers) + 1):
    cell = ws.cell(1, c)
    cell.fill, cell.font, cell.alignment, cell.border = HDR_FILL, HDR_FONT, CENTER, BORDER

for card, wafers in cards.items():
    for i, wafer in enumerate(wafers):
        m = meta[(card, wafer)]
        for p in PARAMS:
            means = mean_map[(card, wafer)].get(p, {})
            line = [card if i == 0 and p == PARAMS[0] else '',
                    m['program'], wafer, m['test_date'], m['mp_tester'],
                    m['die_count'], p]
            line += [round(means[s], 4) if means.get(s) is not None else None for s in (1, 2, 3, 4)]
            ws.append(line)
        # wafer 底色标记（第一行 wafer 信息着色）
        r_start = ws.max_row - len(PARAMS) + 1
        for rr in range(r_start, ws.max_row + 1):
            for cc in range(1, len(headers) + 1):
                cell = ws.cell(rr, cc)
                cell.border = BORDER
                if cc >= 8:
                    cell.number_format = '0.0000'
                    cell.alignment = CENTER
            if i == 0:
                for cc in (1,):
                    ws.cell(rr, cc).fill = CARD_FILL
            for cc in (3, 4, 5, 6):
                ws.cell(r_start, cc).fill = WAFER_FILL
            ws.cell(r_start, 2).fill = WAFER_FILL
            ws.cell(r_start, 7).fill = WAFER_FILL

widths = [18, 26, 9, 19, 10, 10, 15, 12, 12, 12, 12]
for i, w in enumerate(widths, 1):
    ws.column_dimensions[get_column_letter(i)].width = w
ws.freeze_panes = 'A2'

# ---------- Sheet2: 每卡 3 片 wafer 的平均（卡片级汇总） ----------
ws2 = wb.create_sheet("每卡3片平均")
h2 = ["ProbeCard", "参数", "Site1 Mean", "Site2 Mean", "Site3 Mean", "Site4 Mean"]
ws2.append(h2)
for c in range(1, len(h2) + 1):
    cell = ws2.cell(1, c)
    cell.fill, cell.font, cell.alignment, cell.border = HDR_FILL, HDR_FONT, CENTER, BORDER

for card, wafers in cards.items():
    for p in PARAMS:
        line = [card, p]
        for s in (1, 2, 3, 4):
            vals = [mean_map[(card, w)][p][s] for w in wafers if s in mean_map[(card, w)].get(p, {})]
            line.append(round(sum(vals) / len(vals), 4) if vals else None)
        ws2.append(line)
    for rr in range(ws2.max_row - len(PARAMS) + 1, ws2.max_row + 1):
        for cc in range(1, len(h2) + 1):
            cell = ws2.cell(rr, cc)
            cell.border = BORDER
            if cc >= 3:
                cell.number_format = '0.0000'
                cell.alignment = CENTER
        ws2.cell(rr, 1).fill = CARD_FILL
for i, w in enumerate([18, 15, 12, 12, 12, 12], 1):
    ws2.column_dimensions[get_column_letter(i)].width = w
ws2.freeze_panes = 'A2'

# ---------- Sheet3: 说明 ----------
ws3 = wb.create_sheet("数据说明")
notes = [
    ["HL5085CP00 分 ProbeCard 四 Site Mean 统计说明"],
    [""],
    ["数据来源", "ATE 平台 PostgreSQL 数据库 (chip_data, 只读)"],
    ["程序版本", "HL5085CP00_103KM_A00_V10.pgs / V09.pgs；CP4S1CS55085-03 因 V09/V10 下无合格数据，经确认改用 V08.pgs"],
    ["筛选条件", "lots.status='processed'，且每片 wafer 测试数量 (die_count) > 3000"],
    ["取样规则", "每块 ProbeCard 取满足上述条件的、按测试时间最近的 3 片 wafer（同一 wafer 多次测试取最近一次）"],
    ["参数列表", ", ".join(PARAMS)],
    ["Site 定义", "test_items.site: 1=Site1, 2=Site2, 3=Site3, 4=Site4（0 为全 Site 汇总，未采用）"],
    ["统计值", "各参数在各 Site 上的 Mean（测试项级统计，由数据库 test_items.mean 直接读取）"],
    [""],
    ["数据库中 CP4S1CS55085 系列卡号清单（本程序 V09/V10 范围内）"],
    ["CP4S1CS55085-01", "入选，3 片 wafer（V09）"],
    ["CP4S1CS55085-02", "入选，3 片 wafer（V09）"],
    ["CP4S1CS55085-03", "入选，3 片 wafer（V08，2026-11-01/02 测试）；其 V09/V10 下 die_count>3000 的 wafer 均为无分 Site 参数的 Summary 行，故按用户要求改用 V08 程序"],
    ["CP4S1CS55085-05", "入选，3 片 wafer（V09×1 + V10×2）"],
    ["CP4S1CS55085-06", "入选，3 片 wafer（V10）"],
    ["CP4S1CS55085-07", "入选，3 片 wafer（V10）"],
    ["CP4S1CS55085-08", "入选，3 片 wafer（V10）"],
    ["UNKNOWN（未关联卡号）", "入选，3 片 wafer（V09）；原始 CSV 记录未自动关联到具体卡号，请知悉"],
    [""],
    ["生成时间", "2026-11-13"],
]
for line in notes:
    ws3.append(line)
ws3['A1'].font = Font(bold=True, size=13)
ws3.column_dimensions['A'].width = 24
ws3.column_dimensions['B'].width = 90
for row in ws3.iter_rows(min_row=3, max_row=ws3.max_row):
    if row[0].value:
        row[0].font = Font(bold=True)

out = '/app/workspace/hl5085/HL5085_ProbeCard_Site_Mean统计.xlsx'
wb.save(out)

# 控制台预览
print(f"已生成: {out}")
print(f"卡片数: {len(cards)}, wafer 总数: {sum(len(v) for v in cards.values())}, 明细行数: {len(PARAMS)*sum(len(v) for v in cards.values())}")
for card, wafers in cards.items():
    print(f"\n{card}:")
    for w in wafers:
        m = meta[(card, w)]
        print(f"  wafer {w}  {m['test_date']}  die={m['die_count']}  {m['program']}")
