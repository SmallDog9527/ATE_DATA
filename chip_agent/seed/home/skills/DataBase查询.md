---
name: DataBase查询
description: 直接查询 ATE 平台 PostgreSQL 数据库（lots / test_items / bin_summary 等）并统计导出 Excel 报表
whenToUse: "当用户需要查询数据库中的测试数据、Wafer/Lot 良率、ProbeCard 统计、各 Site 参数 Mean/Stdev/CPK 统计或导出 Excel 统计表时使用。关键词：DataBase查询、数据库、查库、ProbeCard、Site、Mean、Wafer、Excel、统计表格"
---

# DataBase查询

## 什么时候用

当用户需要直接从 ATE 平台数据库（PostgreSQL `chip_data`）查询芯片测试数据、良率统计、ProbeCard / 机台分布、各 Site 测试参数（`Mean`、`Stdev`、`Min`、`Max`、`CPK` 等），或将查询结果整理并导出为 Excel 报表时使用。

典型触发句：
- 「帮我从数据库查一下 HL5085CP00_103KM_A00_V10 和 V09 最近三片测试数超过 3000 的 wafer 四个 Site 的 Mean 值并输出 Excel」
- 「按 ProbeCard 统计最近晶圆的良率和参数均值」
- 「查一下某个批次/产品的测试数据」

**关键词**：DataBase查询、数据库、ProbeCard、Site、Mean、Wafer、良率统计、Excel

## 权限与安全规则

- **严格只读**：所有数据库查询工具仅拥有**只读权限**（仅允许 `SELECT` / `WITH ... SELECT`），严禁任何修改、删除或 DDL 操作。
- 如需生成 Excel 文件，使用 `run_python` 调用 `openpyxl`（本机 Python 环境已内置 `openpyxl`，**未安装 pandas**，请直接用 Python 标准库 + `openpyxl` 处理数据与写表）。

## 环境约定（2026-11-13 用户确认）

1. **数据库访问地址**：MCP 数据库工具默认的 `http://127.0.0.1:8000` 在本部署中**不可达**（连接拒绝）。需要访问数据库时，**直接使用 `http://backend:8000`**，可用端点：
   - `GET  /api/ai-db/schema` — 表结构
   - `POST /api/ai-db/query` — 只读 SQL（body: `{"sql": "...", "max_rows": 1000}`）
   - `POST /api/ai-db/lot-param-stats` — 结构化参数统计（programs / min_die_count / recent_wafers_per_card / param_names / sites 等）
   - 用 curl 或 httpx 直连即可，无需鉴权。
2. **生成文件的输出位置**：所有生成的交付文件（Excel/图片等）**默认放入服务器 Temp 目录 `/app/data/Temp`**（对应本地 `D:\ChipAgent\data\Temp`，持久化、用户可直接在 Windows 资源管理器访问）。该目录有清理守护：文件保留 **7 天**后自动删除（每小时扫描）。除 Temp 目录外**不要在服务器其他位置建立临时文件**。
3. **交付方式**：文件生成后必须调用 `present` 工具推送——对话中的文件卡片带有**「下载」按钮**，用户点击即可通过浏览器直接下载；不要给用户提供 127.0.0.1:1234 之类的服务器直链（端口未映射，用户浏览器不可达）。
4. 每片 wafer 多次测试时取最近一次（`DISTINCT ON` 或先按 wafer 去重再取 Top-N）。

## 可用工具

1. `get_database_schema()`：查看数据库核心表（`lots`、`test_items`、`bin_summary`、`product_mappings`、`program_bin_names`、`pgs_uploads` 等）的字段定义与注意事项。
2. `query_lot_param_stats(...)`：结构化查询 Wafer 与分 Site 参数统计，支持 `programs`、`product`、`probecard`、`min_die_count`、`recent_wafers_per_card`、`param_names`、`sites` 等参数。
3. `query_database_sql(sql, max_rows=1000)`：执行只读 `SELECT` / `WITH` SQL，适合复杂聚合、窗口函数分组取 Top-N、多表关联等场景。
4. `get_yield_stats(product, data_type)` / `get_batch_details(batch_id, version)` / `get_chip_info(chip)`：快速查询良率汇总、批次晶圆详情与产品程序概要。
5. `run_python(code, output_file)`：在本地 Python 中处理查库结果并用 `openpyxl` 生成 `.xlsx` 报表。

## 数据库核心结构与查询规范

1. **`lots` 表（晶圆 / 批次主表）**：
   - 常用字段：`id`, `filename`, `product_name`, `lot_id`, `wafer_id`, `program`, `probecard`, `mp_tester`, `die_count`, `pass_count`, `fail_count`, `yield_rate`, `data_type` (`CP`/`FT`), `status`, `test_date`, `osat_name`。
   - **必加条件**：`l.status = 'processed'`（过滤已删除、失败或未完成记录）。
2. **`test_items` 表（测试项分 Site 统计表）**：
   - 常用字段：`lot_id`, `item_number`, `item_name`, `site`, `unit`, `lower_limit`, `upper_limit`, `exec_qty`, `fail_count`, `yield_rate`, `mean`, `stdev`, `min_val`, `max_val`, `cpk`。
   - `site` 含义：`0` = All Sites 汇总，`1` = Site1，`2` = Site2，`3` = Site3，`4` = Site4……
3. **⚠️ Summary 记录与原始 CSV 记录区分（极其重要）**：
   - Summary Excel（`*.xlsx`）入库后在 `lots` 中有 `probecard` 和 `die_count`，但对应的 `test_items` 为 **0 行**；
   - 原始测试数据 CSV（`*.csv`）在 `lots` 中既已自动关联了 `probecard`，又拥有完整的 `test_items` 分 Site 统计值。
   - **因此查询参数 Mean / Stdev / CPK 时，必须关联 `test_items`（`JOIN test_items` 或 `EXISTS (SELECT 1 FROM test_items ti WHERE ti.lot_id = l.id)`）**，避免选中只有 Summary 没有参数明细的记录！

## 标准操作流程

### 场景示例：按 ProbeCard 取每张卡最近 N 片满足测试数的 Wafer，导出指定参数 4 个 Site 的 Mean 到 Excel

1. **查询数据**：调用 `query_lot_param_stats` 或 `query_database_sql`。
   - 使用 `query_lot_param_stats` 示例：
     - `programs`: `["HL5085CP00_103KM_A00_V10", "HL5085CP00_103KM_A00_V09"]`
     - `min_die_count`: `3000`
     - `recent_wafers_per_card`: `3`
     - `param_names`: `["RDS_ON_CC1", "RDS_ON_CC2", "RDS_ON_VCONN1", "RDS_ON_VCONN2", "RON_10_SBU1", "RON_10_SBU2"]`
     - `sites`: `[1, 2, 3, 4]`
   - 或使用 `query_database_sql` 窗口函数一次性精确拉平：
     ```sql
     WITH ranked_wafers AS (
       SELECT
         l.id, l.lot_id, l.wafer_id, l.program,
         COALESCE(NULLIF(TRIM(l.probecard), ''), 'UNKNOWN') AS probecard,
         l.die_count, l.test_date,
         ROW_NUMBER() OVER (
           PARTITION BY COALESCE(NULLIF(TRIM(l.probecard), ''), 'UNKNOWN')
           ORDER BY l.test_date DESC NULLS LAST, l.id DESC
         ) AS rn
       FROM lots l
       WHERE l.status = 'processed'
         AND l.die_count > 3000
         AND (l.program ILIKE '%HL5085CP00_103KM_A00_V10%' OR l.program ILIKE '%HL5085CP00_103KM_A00_V09%')
         AND EXISTS (SELECT 1 FROM test_items ti0 WHERE ti0.lot_id = l.id)
     )
     SELECT
       rw.probecard, rw.lot_id, rw.wafer_id, rw.program, rw.die_count, rw.test_date,
       ti.item_name, ti.unit, ti.site, ti.mean
     FROM ranked_wafers rw
     JOIN test_items ti ON ti.lot_id = rw.id
     WHERE rw.rn <= 3
       AND ti.item_name IN ('RDS_ON_CC1','RDS_ON_CC2','RDS_ON_VCONN1','RDS_ON_VCONN2','RON_10_SBU1','RON_10_SBU2')
       AND ti.site IN (1, 2, 3, 4)
     ORDER BY rw.probecard, rw.test_date DESC, ti.item_number, ti.site
     ```
2. **生成 Excel**：调用 `http://backend:8000/api/ai-db/query` 拉取数据（或把工具返回 JSON 嵌入脚本）并用 `openpyxl` 写入美观的 `.xlsx` 文件，设置表头加粗、列宽自适应、数值保留 4 位小数；文件保存到 `/app/data/Temp`（见「环境约定」），并调用 `present` 推送给用户下载。
3. **结果汇报**：在回复中展示汇总表（每个 ProbeCard 匹配的 Wafer 数、Lot/Wafer 列表）并附上生成的 Excel 文件路径；若某块 ProbeCard 满足条件的 Wafer 不足 3 片，需明确标注提示。
