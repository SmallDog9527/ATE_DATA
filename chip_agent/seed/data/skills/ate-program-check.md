---
name: ate-program-check
description: ATE 测试程序深度检查与验收审计 skill（融合编码规范、OS/漏电规范、编程手册与 HL-TE-B10-R05-V05 ATE 程序验收检查表）
whenToUse: "用户要求检查某一个 ATE 测试程序、做 PGS/test.cpp 程序验收、代码审阅、参数表交叉核对、Bin 映射核查或执行程序检查时激活。典型触发句：「帮我检查一下这个程序」「检查 HLxxxx 程序」「验收这个 PGS 程序」「审查 test.cpp 有没有问题」。关键词：检查程序、程序检查、程序验收、PGS检查、test.cpp检查、程序审计、验收检查表、HL-TE-B10-R05-V05、program-check、pgs-check"
version: v1
---

# ATE 测试程序深度检查与验收审计 Skill（ate-program-check）

> 依据标准：**《HL-TE-B10-R05-V05 ATE 程序验收检查表 (ATE Program Acceptance Checklist)》** + 3+1 协同技能 + 四步数据驱动交叉核对方法。

## 一、何时激活与协同技能（3 + 1 协同体系）

当用户要求检查/审阅/验收某一个 ATE 测试程序（PGS 参数表、Summary Bin、C++ `test.cpp` 源码、Datasheet 一致性）时激活本技能。

执行检查时，按需加载并协同引用以下底座技能：
1. **`coding-standard`（编程参考-编码规范）** — 核心依据：基于量产程序的 STS8200/8300 编码规范，核查 `HardWareCfg`、板卡 API（FOVI/FPVI10/CBIT 量程与挡位）、多工位写法、上下电安全序列、OS/漏电/IQ/RDSON 测试函数模板。
2. **`os-leakage-test-writing`（OS 和漏电测试函数编写规范）** — 专项依据：核查 OS 灌流与量程选择（防灌流贴满量程/钳位）、P2P 漏电（0.3V 小电压、两步量程、`MIRET * 1e6` 单位换算）、AMR Stress、Post-Leakage 与 Delta Leakage 写法。
3. **`programming-manual-kb`（编程手册知识库）** — 细节依据：核对 STS8200/STS8300 板卡 API 合法性、量程常量是否存在（防类似 `FPVI10_10V` / 不存在挡位常量等拼写或平台混用问题）以及板卡最大输出能力。
4. **`datasheet-param-extraction`（Datasheet 参数提取，条件联动）**：
   - **仅当数据包包含 Datasheet 或用户提供了规格书时调用**，核对 EC Table 测试覆盖率、Limit 是否内缩于 Spec、是否存在遗漏/过松/过严。
   - **若 `datasheet` 为空/未上传**：不得猜测规格书数值，必须在报告中明确注明「未上传 Datasheet，规格一致性维度（EC Table 覆盖率与 DS Spec 边界）暂未执行，补传后可追加核对」。

---

## 二、核心检查流水线（四步数据驱动 + 程序化交叉核对）

**严禁仅凭肉眼扫读或泛泛点评！必须按以下四步执行，并用 Python 脚本做确定性交叉核对：**

### Step 1：获取完整数据包并落地
- **场景 A（从平台「程序变更 → AI 程序检查」触发）**：
  - 使用 Prompt 提供的后端内部接口或本地路径拉取完整程序数据包 JSON（包含 `params` 参数表、`summary_bins` / Bin 定义、`source/test.cpp` 完整 C++ 源码、可选 `datasheet`），落地到工作区临时文件再分析。
- **场景 B（用户在对话中说「帮我检查一下 XX 程序」）**：
  - 优先通过平台数据库（`pgs_uploads` 等表 / `query_database_sql`）或 `search_program` / 项目文件工具定位目标产品的最新/指定版本 PGS、`test.cpp` 及关联 Datasheet；
  - 若存在多个版本或缺少关键文件（如只有 PGS 无 `test.cpp`），先明确列出查到的版本或说明仅能覆盖参数表/Bin 维度，切勿凭空编造代码行号。

### Step 2：结构扫描与分段识别（防误报前置）
在运行检查规则前，先用 Python 解析并摸清程序整体结构：
1. 统计总参数数、Summary Bin 行数、`test.cpp` 总行数、平台类型（STS8200 / STS8300）、工位数（`STSSetMultiSite`）、是否含 `test.cpp`、是否含 `datasheet`。
2. **识别参数表多段结构**：拆分 **FT 主测试块 / 复测块 / Inline QA 块**（通过项号区间、参数名后缀 `_QA` / `QA_`、函数名或 Bin 归属识别）。
   - **关键防误报原则**：Inline QA 块与 FT 主块出现同名/近似测试项属于**预期重测**，绝不能把 QA 项误判为「重复参数定义」；同时需明确检查 QA 项是否落在正确分区且遵循 QA 剔除与 Limit 方向规则。
3. 核对项目是否为**老项目沿续**（例如历史 Summary/Bin 沿续旧方案），在报告中予以客观区分。

### Step 3：Python 程序化交叉核对（强制执行）
编写并运行 Python 脚本，对以下维度进行 100% 全量自动化扫描（输出精确项号、参数名与代码行号）：

1. **PGS 参数表 vs `test.cpp` 双向对齐**：
   - 扫描 `test.cpp` 中所有 `StsGetParam` / `SetTestResult` / `TEST_RESULT` 调用索引与参数名，与 PGS 参数表逐项比对，排查索引错位、孤儿参数、未写结果的参数、数组声明大小 vs 循环边界越界。
   - **Delta 基线索引一致性核查**：对所有 Delta 漏电/差值计算（如 `post - pre`、`pre2 - pre1`、`post - pre2`），逐项核对数组下标与引脚/参数序号一一对应，重点防范“减错相邻引脚基线”类隐蔽 Bug（例如索引 15 误减索引 14）。
2. **参数表限值与完整性扫描**：
   - Min > Max 倒置；
   - 缺失上限或下限（验收表要求每项均需有上下限）；
   - 屏蔽/Disable/Skip 项目检测（验收表要求程序无屏蔽项）；
   - 异常量级或单位不一致（如 V/mV、A/mA/uA/nA 换算与 `MIRET` 系数不匹配）；
   - 同一测试段内真正重复的 Param/Symbol；
   - **FT vs QA 限值方向校验**：核对是否满足 `CP <= FT <= QA <= DS`（QA 严于 FT 属于方向倒置高危问题，除非有明确说明）。
3. **SWBin / HWBin 一致性扫描**：
   - 核对 Param 引用的 SWBin/HWBin 是否均在 Summary Bin 中有定义、是否存在未定义 Bin、Pass/Fail Bin 映射是否冲突；
   - 对照《HL-TE-B10-R05-V05》标准 1~20 号 HBIN/SBIN 定义核查偏差。
4. **C++ 源码静态红线扫描**：
   - 检索是否使用禁用的 `MyCbitOn`；
   - 检索继电器闭合后的延时是否 `< 2ms`（`delay_ms` / `Sleep`）；
   - 检索板卡量程常量合法性（结合 `programming-manual-kb` 检查是否存在非法/跨平台常量，如 STS8200 混用 STS8300 常量或不存在的挡位常量）；
   - 检索是否超过板卡实际输出能力（如 `FPVI10` 50V 档最大仅支持 40V）以及量程贴满/钳位风险（如 OS 灌流 `-0.95mA` 或 `1mA` 却配 `FOVI_1MA` 贴满量程）；
   - 检索 `AWG` 或 `for` 循环扫描是否过滤首尾点（如 `if (m > 0 && m < sam - 1)`，避免输出第一点和最后一点导致假 Pass/边界误判）。

### Step 4：人工深读高风险关键函数
脚本扫描完成后，**必须逐行精读**以下核心函数，结合 `coding-standard` 与 `os-leakage-test-writing` 对照检查，并善于用同程序内的正确写法反向交叉印证疑似笔误（例如用 `TEST_POST_LKG` 正确写法反向验证 `TEST_AMR_LKG` 的笔误）：
- 文件头注释与版本变更历史
- `HardWareCfg()`（资源绑定、工位、板卡防呆）
- `InitBeforeTestFlow()` / `InitAfterTestFlow()` / `SetupFailSite()`（上下电顺序、源先置 0 再 OFF、Stop-on-Fail 清理）
- `DeviceCheck` / `BoardID` / `SiteCheck` / 复测 Flag（Trim 防呆 + 关闭 AMR）
- `TEST_OS`（Pre OS 与 Post OS：全引脚含 NC、其余引脚置 0V、灌流与量程）
- `TEST_P2P_LKG`（0.3V、其余 0V、其余 pin 电流量程 ≥ 被测 pin、两步量程）
- 寄存器读写（`Readback_Reg_Pre/Post`、`Reg_Write_Read` 55/AA + 电源电流）
- `TEST_PRE_LKG` / `TEST_AMR_LKG` / `TEST_POST_LKG` / `Delta`（90~100% AMR、100ms 延时、回落正常工作电压复测、Delta 索引）
- `Trim` 序列与 Function 核心函数（Trim 顺序、Post Limit、闭环/多电平 IIC）

---

## 三、《HL-TE-B10-R05-V05 ATE 程序验收检查表》全量验收细则

以下规则全部源自受控文档 **HL-TE-B10-R05-V05 (Released 2026-02-06)**，检查时需逐大类核对。

### 类别 1：程序基本设置、命名与标准 Bin（R3–R24）
1. **程序命名规则（R3）**：符合公司命名规范（如 `HLxxxxFN01_101KU_V/H/L01`、`HL5083ACP00_204KM_A00_V08`）。
2. **参数命名规则（R4）**：按 EC Table 命名（可适当加前后缀）；物理量首字母规范：**电压 `V` 开头、电流 `I` 开头、时间 `T` 开头、频率 `F` 开头**。
3. **标准软件/硬件 BIN 映射（R5–R22）**（老项目沿续历史 Summary/分 Bin 时需标注说明）：

| HBIN | SBIN | 标准定义 |
| :--- | :--- | :--- |
| HBIN1 | SBIN1 | `Pass` |
| HBIN1 | SBIN2 | `DPAT_Pass` |
| HBIN5 | SBIN5 | `Open_Pre` |
| HBIN6 | SBIN6 | `Short_Pre` |
| HBIN7 | SBIN7 | `PTP_Leakage` |
| HBIN8 | SBIN8 | `Readback_Reg_Pre` |
| HBIN9 | SBIN9 | `Reg_Write_Read_Leakage` |
| HBIN10 | SBIN10 | `Pin_Leakage(pre+amr+post+delta)` |
| HBIN11 | SBIN11 | `Mos_Leakage(pre+amr+post+delta)` |
| HBIN12 | SBIN12 | `IQ(open loop)` |
| HBIN13 | SBIN13 | `Rdson` |
| HBIN14 | SBIN14 | `Pin_Leakage(Post+delta)` |
| HBIN15 | SBIN15 | `Readback_Reg_Post` |
| HBIN16 | SBIN16 | `Short_Post` |
| HBIN17 | SBIN17 | `Open_Post` |
| HBIN18 | SBIN18 | `Site_Check` |
| HBIN19 | SBIN19 | `QA_Fail` |
| HBIN20 | SBIN20 | `BG/Vref Trim` |

4. **车规三温条件与顺序（R23，车规适用）**：常温 `25℃` → 高温 `125/150℃` → 低温 `-40℃`（在常温和低温做 QA 测试）。
5. **版本变更记录（R24）**：程序升级产生的各版本变更历史必须记录在 `Test.cpp` 文件头部。

### 类别 2：标准 14 步测试流程与顺序（R25–R38）
检查测试执行顺序是否符合标准流：
1. **`device check`**：输出产品型号及子型号、SiteCheck、Board ID。
2. **`pre openshort`**：测试前 Open/Short。
3. **`pin to pin leakage`**（高低温及 QA 测试除外）。
4. **`readback_reg_pre`**：与步骤 11 同条件，命名用 `pre` 后缀区分。
5. **`reg_write_read + reg_leakage`**：功能/用户寄存器写 `55H` 读 `55H`、写 `AAH` 读 `AAH`，命名 `Reg01_55H` / `Reg01_AAH`，Limit 卡十进制实际值或 Pass（如 `1,1`）；并在写 `AA`/`55` 状态下测量 power pin leakage。
6. **`pre leakage1`**：正常工作电压（最小/典型/最大，建议取最大工作电压）。
7. **`stress`**（高低温及 QA 测试除外）：原则上所有 pin 需做 stress，电压取 `90~100% * AMR`，**stress 时间 `100ms`**，输出电流值且**电流 limit 小于电流量程**（无法测的引脚需备注）。
8. **`pre leakage2`**（高低温及 QA 测试除外）：与步骤 6 同条件，命名用 `pre2` 后缀区分。
9. **`delta leakage 2-1`**（高低温及 QA 测试除外）：stress/AMR 前后电流差值（`pre2 - pre1`）。
10. **`function test`**：含 Trimming 参数和 EC Table 可 ATE 测试参数。
11. **`readback_reg_post`**：与步骤 4 同条件，命名用 `post` 后缀区分。
12. **`post leakage3`**：与步骤 6/8 同条件，命名用 `post` 后缀区分。
13. **`delta leakage 3-2`**：`post - pre2`（高低温和 QA 测试无 AMR/pre2，为 `delta leakage 3-1` 即 `post - pre1`）。
14. **`post openshort`**：与步骤 2 同条件。

### 类别 3：关键测试项与安全/硬件红线（R39–R73）
1. **防呆机制（R39, R40, R43, R73）**：
   - 有 **Board ID** 检查（R39）与 **Site-Check** 工位防呆（R40）。
   - 添加复测 **Flag**，用于复测时的 **Trim 防呆** 和 **关闭 AMR**（R43）。
   - QTMU / DIO / ACSM / QVM / HVI 等板卡通道在程序中做防呆处理（R73）。
2. **Open/Short 专项（R41, R42）**：
   - **所有管脚包括 NC 空脚**均需测 O/S；测某一管脚时其余管脚必须置 `0V`，Pin-to-Pin 测 O/S，Sink/Source `1mA` 电流（注意量程留余量，避免 `1mA` 贴满 `1mA` 挡位钳位）。
   - O/S Limit 满足 `mean ± 0.1V`（挂大电容的 power pin 可放宽至 `±0.15V` 或 `±0.2V`，特殊情况需备注）。
3. **P2P Leakage 专项（R44, R45）**：
   - 被测 pin 给 `0.3V`（非 0.3V 需备注），其他 pin 给 `0V`；
   - **其他 pin 的电流量程必须不小于测量 pin 的电流量程**；
   - Limit 正常卡控 `[-0.1, 0.1] uA`，特殊 pin 可卡控 `[-0.1, 0.2] uA`（特殊情况按 `CPK > 1.67` 且 `< 10` 制定）。
4. **寄存器与 MOS/QRB 漏电专项（R46–R49）**：
   - 寄存器读写测试 Pre & Post 两次，且必须卡有效 Limit（R46），同时测量电源 pin 电流（R47）。
   - 含内部 Power MOS 的产品：检查是否覆盖 GDS 6 个方向 Body Diode Stress（function 前，避免叠加导致 stress 超 100ms）及 Post 最大工作电压漏电 + `Delta = Post - Pre`（R48，适用时）。
   - Hynix 产品：检查 QRB gate leakage 的 Stress + Function 后最大工作电压 gate leakage 及 Delta（R49，适用时）。
5. **EC Table、上下限与屏蔽项（R50–R54）**：
   - 核对 EC Table 无遗漏测试项（R50）、Limit 在 EC Table Spec 内（R51）；
   - 程序末尾必须包含 Post OS + Post Leakage + Delta Leakage（R52）；
   - **每个测试项目必须有上下限**（R53）；
   - **程序无屏蔽项目**（R54）。
6. **电源安全、量程与继电器红线（R55–R65）**：
   - **Stop-on-Fail（`SetupFailSite`）及 After-Test（`InitAfterTestFlow`）中，所有测试机源必须先置 `0` 再切换为 `OFF`**（R55, R62）。
   - **严禁超过板卡能力设定电压/电流**（R56，如 `FPVI10` 50V 档最大输出仅 `40V`）。
   - **AMR Stress 条件**：AMR 电压延时 `100ms` 后输出 AMR 下漏电，再降回正常工作电压复测漏电（R57）。
   - **共地源上下电顺序**：下电必须严格遵循上电的倒序——**「后上先下」**（R58）。
   - **量程检查无钳位风险**（R59）。
   - **继电器无热切换**（R60，切继电器前源应先置 0/断流）。
   - **继电器闭合 delay 为 `2~3ms`，不得小于 `2ms`**（R61，G6K 等参考规格书）。
   - **AWG / For 循环扫描防呆**：扫描范围必须大于测试 Limit，并排除第一个点和最后一个点（R63，如 `if (m > 0 && m < sam - 1)` 才输出触发值，否则输出 fail 值）。
   - **多电平 IIC 覆盖**：按 Datasheet 支持 `1.2/1.8/2.8/3.0V` 等不同电平，建议在 `readback_reg_pre` / `function` / `readback_reg_post` 按「低-中-高」顺序覆盖（R64）；复用 IIC 引脚需考虑误触发筛选（R70）。
   - **严禁使用 `MyCbitOn`** 操作继电器（R65）。
7. **Trim、闭环/Scan 与 QA 专项（R66–R72）**：
   - **Trim 顺序（R66）**：必须为 `1.基准电压 → 2.基准电流 → 3.频率 → 4.其他 Trim 参数`，保证后项不影响前项结果。
   - 闭环测试需确认无 kill 器件风险及不同电源上电速率（R67, R68，适用时）；Scan 测试逻辑覆盖率 ≥ 90%（R69，适用时）。
   - **Inline QA 专项（R71）**：优先采用 Inline QA，且 **QA 程序必须剔除：大电压、大电流、Rdson、Stress、Trim、纳秒级 Time 参数**。
   - **Limit 关系与 Guardband（R72）**：满足 **`CP <= FT <= QA <= DS`**；关键/marginal 参数需留 Guardband；无特殊情况 `CPK > 1.67` 且 `< 10`；Trim Pre Limit 在可 Trim 范围上适度放开，Trim Post Limit 按 Target `±0.75 ~ 1 LSB` 卡控。

### 类别 4：机台与实验室测试验证项（R74–R84，人工/实验待确认清单）
以下项目**无法仅从静态代码与 PGS 文件判定是否完成**，严禁误报为代码 Bug，而应在报告末尾以「📋 机台/实验室验收待办核对表」形式输出，提醒工程师逐项闭环：
- **R74 空测防呆**：连好所有硬件含 Socket，全 Site 关闭 Stop-on-Fail 空测，检查 OS 是否挂电容、AWG 扫描是否防呆、有无 Offset 异常。
- **R75 Golden Unit**：AE Bench Correlation 完成后制作 20 颗 Golden Unit 并保留 Rawdata（用于 Site/硬件/机台间 Correlation）。
- **R76 Spike Check**：全引脚上下电过冲/毛刺波形抓测（覆盖 FT + Inline QA + Offline QA，每引脚至少 2 张图：全程序波形 + 最大电压下波形）。
- **R77 安全性验证**：每 Site 压 1 颗芯片 Loop 1000 次无损坏（FT + Inline QA + Offline QA）。
- **R78 稳定性验证**：每硬件每 Site 至少 3 颗各 Loop 100 次，保存数据并分析分布。
- **R79 Site 一致性**：1 颗 Golden Unit 依次在每个 Site Loop 100 次，确认分布一致。
- **R80 Site 抗干扰**：每 Site 同时压 1 颗 Golden Unit Loop 100 次，轮换顺序（如 `1-2-3-4` → `4-1-2-3` → `3-4-1-2`）重复对比。
- **R81 BIN1 全参数 Retest**：1 片 Wafer 或 2K（FT）BIN1 全参数复测保证 100% Pass（使用 FT 程序）。
- **R82 CPK 分析**：PR 前输出各参数 CPK，`< 1.67` 参数需备注说明。
- **R83 Offline QA 程序**：建立 QA Offline 程序用于 Golden Unit 验证或离线 QA（Online QA 放 FT 后）。
- **R84 Correlation 验证**：确认 Bench/机台 Correlation 已完成。

---

## 四、输出规范与质量红线

1. **必须给证据，禁止空谈**：每一条发现的问题必须标明：
   - 精确位置（PGS 参数项号 / 参数名 / SWBin / HWBin，或 `test.cpp` 具体行号与关键代码片段）；
   - 违反的依据条款（如 `HL-TE-B10-R05-V05 R65`、`coding-standard`、`os-leakage-test-writing`）；
   - 实际风险影响与可直接落地的修改建议。
2. **结论分级结构（报告模板）**：
   - **概览卡片**：产品/程序名、平台/工位数、参数分段结构（FT / Retest / QA）、源码与 Datasheet 就绪状态、综合结论（通过 / 有条件通过 / 需修改后复审）。
   - **🔴 高危阻断项（P0 — 必改，含逻辑 Bug / 烧片风险 / 索引错误 / 限值倒置 / 非法常量）**
   - **🟠 验收不合规项（P1 — 对照 HL-TE-B10-R05-V05 的流程、安全、QA 剔除、Bin 规范偏差）**
   - **🟡 规范建议与待确认项（P2 — 命名规范、老项目沿续确认、未上传 Datasheet 提醒）**
   - **✅ 正向确认项（已核实符合规范的关键写法，增强评审可信度）**
   - **📋 机台/实验室验证待办清单（R74–R84）**
3. **报告交付**：检查完成后，生成结构化 Markdown 报告文件并通过 `present` 工具交付（如当前环境支持 `present`），同时在对话中先输出精炼的执行摘要与高危问题清单。
