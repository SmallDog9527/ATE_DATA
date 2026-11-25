---
name: cp-data-query
description: CP测试数据查询 skill（2026-10-28 起 TMS 工具直查全厂 CP：query_tms_data 默认含 CP；截图 OCR 仅作兜底）
whenToUse: "用户问「最近CP测试的数据」「CP最近在产什么芯片」「查CP良率/批次」「生产数据」「良率」时使用。**关键词**：CP测试、CP数据、晶圆测试、UCD-CP、生产数据、良率"
---

# CP 测试数据查询 skill

## 核心认知：工厂清单与数据通路

**已证实的 CP 工厂（2026-10-28 排查）**：
| 工厂 | 业务 | 我的工具可见 | 记录/产品特征 |
|---|---|---|---|
| UCD-CP | CP | ❌ | 产品 `WL` 后缀（HL7603GWL05-AC、HL7613AWL06-AC 实证）；记录名 `{批号}_{晶圆号}_{代码}_{时间戳}.zip`；路径 `/CP DATA/ACCOTEST/{产品}/{批号}/` |
| CMC | CP+FT | ✅ | CP 产品 `SC01Q1` 格式（HL85204SC01Q1、HL851L216SC01Q1、HL85216ASC01Q1 实证）；记录名 `T{n}_FT{批次日期}_{批号}_{类型}.zip`（**CMC 的 CP 记录文件名也带 FT 段**，以产品 .pgs 是否 SC01Q1 判别） |
| UCD-FT | FT | ✅ | 产品 `FN01Q1/GA01J` 封装格式；未见过 CP 记录（UCD 家 CP 全在 UCD-CP） |

**判定技巧**：
- **2026-10-28 修复后**：query_tms_data 默认查 FT+CP（datatype 0/4/9），UCD-CP 的 HL76xxWL 系列直接能查到，不再需要截图兜底；`get_chip_info` 返回空也先直接 `query_tms_data(product=芯片号)` 试一次
- `get_chip_info(chip)` 的 factories 字段 = 该芯片全部工厂（如 HL85204 → ["CMC"]），扫一批芯片可枚举工厂集合
- 同芯片 FT 在视图（factories:["UCD-FT"]）但 CP 查不到 → CP 在 UCD-CP 或其他不可见工厂（实证：HL85214/HL8441/HL8112/HL8520E/HL8550E 均只有 FT）
- query_tms_data 的 product 是精确匹配（不带 .pgs）；date 结果为空且 source=cache 时可能是缓存，不带日期重查一次确认
- **工厂全集的权威来源**：用户 Data Center（HMI TMS）"工厂"下拉——工具视图（仅 UCD-FT+CMC，跨 2025-2026 多时段扫描验证）不是全集。ACC/PC 代号 CP 项目（ACC26/04/09/11/27、PC009AD、PC011AC）与 HL 封装 CP（HL850C、HL3115、HL5099 等）get_chip_info 全空，工厂属待确认清单，需问用户或看 Data Center 下拉

## 通路 A：CMC / UCD-FT（工具直查）

1. `get_chip_info(chip)` 拿该芯片全部产品型号（pgs 全名列表）
2. `query_tms_data(product=完整产品名, date_from, date_to)` 逐变体查
   - product **精确匹配**、不带 `.pgs` 后缀；`HL7603` 这类简称查不到
   - 返回 `source=cache` 且空 → 可能是缓存空结果，去掉日期参数重查一次（live）
   - limit>20 无效：每页硬顶 20 条、无翻页参数，按产品名精确查可绕开
3. 记录成组出现：FT1（初测，数千~数万颗）→ RT1/RT2（复测，良率低是正常的）→ 同名 `(QA)` 文件（程序抽验，80~170 颗）
4. `query_ftp_files` 经常整库为空（索引未同步），不可依赖

## 通路 B：UCD-CP（截图 → OCR）

### B1. 向用户要截图
HMI Test Management System → Data Center（数据分析页），筛选"量产数据"，表格列：名称 / 产品名称 / 晶圆编号 / 工厂 / 路径 / 测试机型 / 测试项 / 总数 / 良品数 / 良率 / 状态。

### B2. 预处理
聊天附件路径**无扩展名**，先复制：
```powershell
Copy-Item "<附件sha256路径>" "D:\ChipAgent\workspace\xxx.png" -Force
```

### B3. 识图（两级方案）
1. **首选** `vision_read(image_path=png路径, question=…)`：云视觉，识别质量最好；`WinError 10060` 超时连出 2 次即放弃
2. **备选** Windows 本地 OCR（离线可用）。⚠️ pwsh 7 不支持 WinRT，**必须** `powershell.exe 5.1` 跑：
```powershell
powershell.exe -ExecutionPolicy Bypass -File "D:\ChipAgent\home\skills\cp-ocr-tools.ps1" -Action full -ImgPath "D:\...\x.png" -Segs 4 -X0 0.5
```
（full = 右侧表格区切 4 条带 ×2 放大 → 逐段 OCR，每段一个 seg_i.txt；小图用 `-Action ocr` 直接整图）

### B4. OCR 结果解读规则
- Data Center 表格是**列式布局**，OCR 文本按列分组输出（先全部名称、再全部产品名…），需按行号手工对齐
- 文件名格式：`{批号}_{晶圆号}_{代码}_{YYYYMMDDHHMMSS}.zip`；同名 `(QA).zip` 成对出现 = 抽验
- 路径列含产品真名与批号：`/CP DATA/ACCOTEST/{产品名}/{批号}/`
- 良率粘连修复：`9&87％` → 98.87%；用 良品数/总数 反算验证
- **0↔1 混淆高发**（7613↔7603）：用路径列 + `search_program`（网盘程序库）交叉验证拼写，再结合用户口述校正
- 大图数字粘连严重时必须走分段放大，整图 OCR 只用来定位结构

### B5. 其他注意
- `run_python` 做图像处理可能超时（3 分钟），图像裁剪优先 PowerShell + System.Drawing
- OCR 脚本已固化：`D:\ChipAgent\home\skills\cp-ocr-tools.ps1`（cut / ocr / full 三模式）

## 辅助验证

- `search_program(keyword=芯片名)`：网盘测试程序库（`\\192.168.1.111\Tester\`），确认产品真实拼写、程序版本、owner；产品程序名规律 `{芯片}{WL修订}_{载板}_{A00_Vxx}`
- `mail_search(query=型号)`：TE 周报 / Datasheet 更新邮件佐证产品线状态；搜"CP"噪音大，搜具体型号更准
- 用户口述是最强事实来源：与工具结果矛盾时优先信用户，再找数据通路差异原因（如本例：用户说"只有7603"→ 数据在 UCD-CP → 工具看不到）

## 输出模板

> 最近 N 天 CP 在产（工厂 X）：**产品A**（批次 X，日期范围，每片 ~Yk 颗，共 Z 片，良率 W%）；**产品B**（…）。
> OCR 反推的行标注 `~`，请用户导出精确核对；附注工厂归属与查询方法，说明与上次结论的差异原因。

## 踩坑记录（2026-10-28 实战）

1. TMS 工具视图只有 UCD-FT + CMC 两个工厂；HL7603 系列（UCD-CP）get_chip_info/query_tms_data 全空是**正常现象**，不是查询姿势错
2. vision_read 直接传附件原路径报"无扩展名"错 → 先 Copy-Item 成 .png
3. pwsh 7 报"找不到类型 [Windows.Media.Ocr.OcrEngine…]" → WinRT 只在 PowerShell 5.1 可用
4. 同一截图里可能混多条产品线（本例 7603G + 7613A），别只按用户口头单一型号过滤，如实分组呈现
5. **配套 .ps1 必须保持纯 ASCII**：write/edit 工具产出的是无 BOM UTF-8，PowerShell 5.1 按 ANSI 误读中文注释会直接毁掉 param 块（报"找不到参数"）；中文说明放本 md，脚本内只用英文注释
6. **PowerShell 变量不区分大小写**：`$segs = ...` 会覆盖 param `[int]$Segs`，且 Int32 类型约束会拒绝 Object[] 赋值（报"Cannot convert System.Object[] to Int32"）——给函数返回值起变量名时避开所有 param 名（已用 $cutFiles）
7. 函数内用 Write-Output 打状态信息会污染返回值管道 → 状态输出一律用 Write-Host，return 只返回真正的数据


## 2026-10-28 工具修复（重要）

- TMS `paging.do` 的 `datatype` 实测含义：**0=UCD-FT（FT量产6.3万行）、4=UCD-CP（CP量产60.9万行）、9=HTJS/CM/chipex/LBS 的 CP（5677行）、5=DBH-WAT、1/2=工程/内部**
- MCP `query_tms_data` 已支持 `data_kind` 参数（FT/CP/WAT），**默认空=FT+CP 全查**，行内含 factory/test_state/wafer/lot
- 实证：HL7613 CP 共 3668 行，最新批 H0TG07（27日晚测试、28日早 06:57 上传），片19~22 良率 98.6%~99.0%
- UCD FTP `/CP_DATA/ACCOTEST/{产品}/{批次}/` 只有目录骨架无数据文件，datalog 明细才需要 Data Center 截图
