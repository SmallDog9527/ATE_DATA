---
name: yield-analysis
description: 良率与数据分析 skill（含按数据文件名/页面Lot数据及用户勾选重点参数分析，输出完整测试报告并调用 present 交付）
whenToUse: "用户问\"良率怎么样\"\"怎么分析良率\"\"哪批良率低\"、在数据分析页面点击「AI分析」、或给出完整数据文件名（如 KFR0988-01_20261109210246_1_2.csv）要求分析良率/分布/重点参数/出测试报告时激活。"
---

# 良率与数据分析 skill

## 什么时候用
- 用户问"良率怎么样""怎么分析良率""哪批良率低"时激活。
- 用户给出**完整数据文件名**（如 `KFR0988-01_20261109210246_1_2.csv`）要求分析良率/分布/出报告时激活。
- 用户在数据分析页面点击 **「AI分析」**（传入当前页面 `lots.id`、Summary 统计及用户勾选的重点参数）时激活。

## 怎么用

### 第一步（必须）：先查数据是否入库
- 若请求中已直接给出 `lots.id`（如从数据分析页触发），直接用该 `lots.id` 查询 `test_items` 与 `bin_summary`，**无需再去文件系统查找本地 CSV 文件**。
- 当用户仅给出完整数据文件名时，**第一步先查 ATE 数据库是否已收录该文件**，不要先去本地文件系统/网盘找文件：

```sql
SELECT id, filename, product_name, lot_id, wafer_id, program, data_type,
       die_count, pass_count, fail_count, yield_rate, test_date, status
FROM lots WHERE filename ILIKE '%<文件名去掉扩展名>%' ORDER BY test_date DESC LIMIT 20
```

- **已入库**：取 `status='processed'` 的记录（通常为最终合并版），记下 `lots.id`，直接基于库内 `test_items` / `bin_summary` 做分析，无需找原始文件。
- **未入库**：明确提醒用户——"该数据文件尚未入库，请先将数据上传至 ATE 平台入库后再分析"，不要凭空编造数据，也不必长时间搜索本地环境。

### 后续分析步骤
1. **汇总基础信息与良率**：基于 `lots` 表或页面传入的 Summary，梳理总测数、PASS 数、首测良率 vs 最终良率（重测挽回比例）、测试机台、探针卡、Site 数。
2. **Bin 分布与 Top 失效项分析**：
   - 用 SQL 查 `bin_summary`（注意 `bin_summary` 有 `data_range='original'/'final'` 两套；只读查询时请显式列出 `bin_number, bin_name, site, count, ROUND(percentage::numeric,2) AS pct, data_range`，勿直接 `SELECT comment` 以免只读校验误判关键字）。
   - 用 SQL 查 `test_items`（`lot_id=<lots.id>`，`site=0` 为全站汇总、`site>0` 为分 Site）按 `fail_count` 排序找主要失效项。
3. **重点参数深度分析（若用户勾选了指定参数）**：
   - 针对用户勾选的每一个重点参数，详细分析其上下限（`lower_limit` / `upper_limit`）、实测极值（`min_val` / `max_val`）、均值与标准差（`mean` / `stdev`）、过程能力指数（`cpk`，`<1.0` 标红告警、`<1.33` 提示关注）、失效率（`fail_count` / `fail_rate`）以及分 Site 均值一致性（`Mean_S1..Sn`、`Mean Delta`、`Mean_%`，排查是否存在特定 Site 探针卡接触或通道偏倚）。
4. **生成报告并调用 `present` 交付**：
   - 将完整 Markdown 分析报告写入 `/app/data/Temp/<文件名或Lot标识>_AI分析报告.md`（若需表格对比可同时生成 `.xlsx`），然后调用 `present` 工具推送文件，并在对话框中直接输出完整的结构化分析结论与改进建议。

## 良率判断标准
- ≥95%：正常
- 90%-95%：需关注
- <90%：异常，需分析原因
