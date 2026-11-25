# -*- coding: utf-8 -*-
"""在已生成的 Excel 中追加分析 Sheet"""
import json
from collections import defaultdict
from openpyxl import load_workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

PARAMS = ["RDS_ON_CC1","RDS_ON_CC2","RDS_ON_VCONN1","RDS_ON_VCONN2","RON_10_SBU1","RON_10_SBU2"]
PATH = '/app/workspace/hl5085/HL5085_ProbeCard_Site_Mean统计.xlsx'

d = json.load(open('/app/workspace/hl5085/raw_stats.json'))
data = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
meta = {}
for r in d['rows']:
    card = r['probecard'] or 'UNKNOWN'
    data[card][r['wafer_id']][r['item_name']][r['site']] = r['mean']
    meta[(card, r['wafer_id'])] = r['program'].replace('.pgs','')

order = sorted(data, key=lambda c: 'zz'+c if c=='UNKNOWN' else c)

def card_site_avg(card, p):  # 3片平均后的各site mean
    out = {}
    for s in (1,2,3,4):
        vals = [data[card][w][p][s] for w in data[card] if s in data[card].get(p, {}).get(w, {}).get(p, {})] if False else []
        vals = []
        for w in data[card]:
            if p in data[card][w] and s in data[card][w][p]:
                vals.append(data[card][w][p][s])
        if vals: out[s] = sum(vals)/len(vals)
    return out

def card_total_avg(card, p):
    vals = []
    for w in data[card]:
        if p in data[card][w]:
            vals += [data[card][w][p][s] for s in (1,2,3,4) if s in data[card][w][p]]
    return sum(vals)/len(vals) if vals else None

HDR_FILL = PatternFill('solid', fgColor='C00000')
HDR_FONT = Font(bold=True, color='FFFFFF', size=11)
SEC_FONT = Font(bold=True, size=12, color='1F4E79')
THIN = Side(style='thin', color='999999')
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
CENTER = Alignment(horizontal='center', vertical='center')
WARN_FILL = PatternFill('solid', fgColor='FFF2CC')

wb = load_workbook(PATH)
if '分析结论' in wb.sheetnames:
    del wb['分析结论']
ws = wb.create_sheet('分析结论', 1)

r = 1
ws.cell(r, 1, 'HL5085 ProbeCard 分 Site Mean 分析结论').font = Font(bold=True, size=14); r += 2

# ---- 结论要点 ----
ws.cell(r, 1, '一、主要结论').font = SEC_FONT; r += 1
conclusions = [
    '1. 各卡 Site 偏移模式高度一致：RDS_ON_CC1 均为 S2 最高、S3 最低（S2>S1≈S4>S3）；RDS_ON_CC2 相反（S1/S4 高、S2/S3 低）；'
    'RDS_ON_VCONN1/VCONN2 呈 S2/S3 ≈ 0.88~0.95Ω、S1/S4 ≈ 0.55~0.57Ω 的双组模式；RON_10_SBU1/SBU2 各 Site 基本一致（极差<1.2%）。',
    '2. 该 Site 模式在全部 8 组硬件（含 -03 的 V08 数据）上完全一致 → 属于芯片/通道设计的固有差异，不是探针卡或接触问题。',
    '3. CP4S1CS55085-06 与 CP4S1CS55085-03 两组明显偏高：RDS_ON_CC1/CC2 高约 5~8%，RON_10_SBU1/SBU2 高约 6~8%'
    '（两组 RON 均在 11.3Ω 左右，其他卡 10.5~10.7Ω），VCONN 也为各组最高。'
    '注意：-03 为 V08 数据（2026-11-01/02），-06 为 V10 数据（2026-11-12/13），两组在不同时间、不同程序下均偏高，'
    '建议分别核查两卡（接触电阻/探针磨损/清洁）或其对应批次晶圆。',
    '4. CP4S1CS55085-02 略偏高（RON 约 +1%，CC1/CC2 约 +1~2%），幅度小，可观察。',
    '5. 程序版本本身无系统差异：V09 与 V10 排除 06 卡后各参数平均值差异 <0.2%（表面上 V10 高 0.8~1.7% 全是 06 卡只测 V10 造成的混淆）；'
    '-03 的 V08 数据与其他版本无可直接对比的同期卡组，但其 Site 模式与其余卡一致。',
]
for c in conclusions:
    ws.cell(r, 1, c).alignment = Alignment(wrap_text=True, vertical='top')
    ws.row_dimensions[r].height = 30
    r += 1
r += 1

# ---- 表A: 每卡×参数 4Site 平均与极差 ----
ws.cell(r, 1, '二、每卡×参数：4 Site 平均及 Site 间极差（3 片 wafer 平均）').font = SEC_FONT; r += 1
head = ['ProbeCard','参数','Site1','Site2','Site3','Site4','Site间极差','极差%']
for i, h in enumerate(head, 1):
    cell = ws.cell(r, i, h); cell.fill, cell.font, cell.alignment, cell.border = HDR_FILL, HDR_FONT, CENTER, BORDER
r += 1
for card in order:
    for p in PARAMS:
        avg = card_site_avg(card, p)
        vals = list(avg.values())
        spread = max(vals)-min(vals); rel = spread/(sum(vals)/len(vals))*100
        row = [card, p] + [round(avg[s],4) for s in (1,2,3,4)] + [round(spread,4), f'{rel:.1f}%']
        for i, v in enumerate(row, 1):
            cell = ws.cell(r, i, v); cell.border = BORDER
            if i >= 3: cell.number_format = '0.0000'; cell.alignment = CENTER
        r += 1
r += 1

# ---- 表B: 卡与卡对比 ----
ws.cell(r, 1, '三、卡与卡对比：各卡 4Site 总平均（参数 × 卡）').font = SEC_FONT; r += 1
head = ['参数'] + order + ['卡间极差','极差%']
for i, h in enumerate(head, 1):
    cell = ws.cell(r, i, h); cell.fill, cell.font, cell.alignment, cell.border = HDR_FILL, HDR_FONT, CENTER, BORDER
r += 1
for p in PARAMS:
    avgs = {c: card_total_avg(c, p) for c in order}
    vals = [v for v in avgs.values() if v is not None]
    spread = max(vals)-min(vals); rel = spread/(sum(vals)/len(vals))*100
    row = [p] + [round(avgs[c],4) for c in order] + [round(spread,4), f'{rel:.1f}%']
    for i, v in enumerate(row, 1):
        cell = ws.cell(r, i, v); cell.border = BORDER
        if i >= 2: cell.number_format = '0.0000'; cell.alignment = CENTER
    # 高亮最大值（异常卡）
    mx = max(vals)
    for i, c in enumerate(order, 2):
        if avgs[c] is not None and abs(avgs[c]-mx) < 1e-9 and rel > 3:
            ws.cell(r, i).fill = WARN_FILL
    r += 1
r += 1

# ---- 表C: V09 vs V10 ----
ws.cell(r, 1, '四、程序版本对比：V09 vs V10（4Site 总平均）').font = SEC_FONT; r += 1
head = ['参数','V09 全部','V10 全部','V09 排除06卡','V10 排除06卡']
for i, h in enumerate(head, 1):
    cell = ws.cell(r, i, h); cell.fill, cell.font, cell.alignment, cell.border = HDR_FILL, HDR_FONT, CENTER, BORDER
r += 1
for p in PARAMS:
    def ver_avg(ver, exclude06=False):
        vals = []
        for (card, w), prog in meta.items():
            if exclude06 and card == 'CP4S1CS55085-06': continue
            if ver in prog and p in data[card][w]:
                vals += [data[card][w][p][s] for s in (1,2,3,4) if s in data[card][w][p]]
        return sum(vals)/len(vals) if vals else None
    row = [p] + [round(v,4) for v in (ver_avg('V09'), ver_avg('V10'), ver_avg('V09',True), ver_avg('V10',True))]
    for i, v in enumerate(row, 1):
        cell = ws.cell(r, i, v); cell.border = BORDER
        if i >= 2: cell.number_format = '0.0000'; cell.alignment = CENTER
    r += 1

widths = [20, 16, 13, 13, 13, 13, 13, 13, 13, 13, 13, 11, 9]
for i, w in enumerate(widths, 1):
    if w: ws.column_dimensions[get_column_letter(i)].width = w
# 结论区合并显示
for rr in range(3, 3+len(conclusions)+1):
    ws.merge_cells(start_row=rr, start_column=1, end_row=rr, end_column=13)

wb.save(PATH)
print('已追加分析结论 Sheet，总 Sheet:', wb.sheetnames)
