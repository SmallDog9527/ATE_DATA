---
name: ate-program-generation
description: ATE 测试程序一站式生成 skill
whenToUse: "用户要求：给新芯片项目从头写 ATE 测试程序、生成 .treg、生成测试参数表、生成 PinList 资源表、生成 test.cpp、生成 PGS 程序、做 TestPlan 覆盖率审计时激活。 关键词：ATE、测试程序、treg、PGS、test.cpp、PinList、测试参数、STS8200、STS8300、AccoTEST、华峰"
---

# ATE 测试程序一站式生成 skill

## 什么时候用
用户要求：给新芯片项目从头写 ATE 测试程序、生成 .treg、生成测试参数表、生成 PinList 资源表、生成 test.cpp、生成 PGS 程序、做 TestPlan 覆盖率审计时激活。
关键词：ATE、测试程序、treg、PGS、test.cpp、PinList、测试参数、STS8200、STS8300、AccoTEST、华峰

## 系统选择
先确认目标系统（如果用户没说就问）：
- **STS8200**：DIO + FOVI/FPVI10 + CBIT128 + QTMU_PLUS，`StsSetModuleToSite` 绑定
- **STS8300**：DCM + FOVIe/FPVIe/FXVIe + CBITe + QTMUe，`STSCBITeMultiSiteBind` 绑定
- **两系统都支持 TREG trim 模式**

## 项目标准目录结构
```
<ProjectName>/
  1Datasheet/        — 芯片规格书 (.pdf)
  2Schmeatic/        — 原理图和网表 (.NET, .pdf)
  3TestPlan/         — 测试计划 (.xlsx)
  4RegesterMap/      — 寄存器映射表 (.xlsx, TrimReg sheet)
  output/            — 生成的所有文件
```

## 完整流水线（7步）

### Step 1: 项目发现
1. 扫描 1Datasheet/、2Schmeatic/、3TestPlan/、4RegesterMap/ 四个子目录
2. 定位所有输入文件（.pdf/.NET/.xlsx）
3. 加载测试机知识库

### Step 2: .treg 文件生成
1. 解析 4RegesterMap/*.xlsx 的 TrimReg sheet
2. 从第一个寄存器地址（如 0x4400）到最后一个（如 0x4494）
3. 提取每个非 RESERVED 位域，RESERVED 位映射为 Dummy = 0
4. 从 3TestPlan/*.xlsx 的 Typ. 列匹配 Target 值
5. 输出 output/<ProjectName>.treg

### Step 3: 网表拓扑提取
1. 解析 2Schmeatic/*.NET 文件
2. 提取 DUT RefDes（IC1_S1~IC1_S8）、继电器矩阵（K1~Kn）
3. 映射 DUT 物理引脚到网络名
4. 输出 output/netlist_<ProjectName>.json 和 .spice

### Step 4: PinList & ATE 资源表
5 个 Sheet：
- **Summary**：测试机/站点信息 + 引脚定义（含 AMR 电压范围）
- **EC_Table**：Datasheet 电气规格逐字抄录
- **Pin_List_Summary**：多站点引脚记录 + STS 卡型号
- **ATE_Resource_Mapping**：引脚→信号→仪器矩阵
- **Relay_Control_Matrix**：继电器切换矩阵

### Step 5: 测试参数表生成（核心）

#### 格式规则（严格遵守）
- Function/Param/Symbol 全部大写
- Format = 4，SubUnit = 1
- Min_/Max_ 浮点最多 4 位小数
- 参数名全局唯一：整表不能有重名 Param 或 Symbol
- 最后列必须是 Test Condition，包含：电源设置 + 继电器 + General Setup + Power Off

#### 引脚排序规则
Power(P) → Input(I) → Output(O) → I/O

#### 标准测试流程（按芯片类型选择）

**电源芯片（Buck/LDO/PMIC）— 14步 Checklist 流程**
1. **SITECHECK** — DUT 存在检测（force 0.5V on VIN, measure current）
2. **PARTNUMBER** — 读 Part Number + flags via I2C
3. **OS** — Pre Open/Short（force -1mA, measure voltage）
4. **ILK** — Pin-to-Pin Leakage（每个pin加正常工作电压，其余0V，测uA）
5. **REG_PRE** — Trim 前寄存器回读
6. **REG_WR** — 寄存器写读测试（写55读55→写AA读AA→写55读55 + reg_leakage）
7. **ILK1** — Pre-Leakage1（正常电压漏电，同 ILK 方法）
8. **AMR** — Absolute Maximum Rating 应力（每个pin加DS abs max电压，其余GND，100ms，测mA）
9. **ILK2_DLK** — Post-AMR Leakage2 + Delta（同 ILK 方法 + delta=ILK2-ILK1）
10. **TRIM_xxx** — 每个 trim 项目独立 function（见下方 Trim 拆分规则）
11. **参数测试** — VIN_UVLO / IQ_ISD / VIN_OVP / VEN / VFB / RON / FSW / ILIM / TOTP / VPG / TIMING 等
12. **REG_POST** — Trim 后寄存器回读
13. **ILK3** — Post-Trim Leakage3（同 ILK 方法 + delta=ILK3-ILK2）
14. **OS_POST** — Post Open/Short + OTP_BURN

**Sensor/MCU 芯片 — 19步流程**
1. **TEST_INFO** — Part_No, TRIM flag, BoardID, Rload
2. **TEST_OS** — 所有非 GND 引脚 Open/Short（force -100uA, clamp [-0.7V, 0.25V]）
3. **TEST_P2P** — Pin-to-Pin 漏电 @ ~0.2V
4. **TEST_LKG_NORMAL** — AMR 前正常电压漏电
5. **TEST_AMR** — AMR 电压应力 + 漏电（100ms stress）
6. **TEST_POST_LKG1** — AMR 后漏电 + DELTA1
7. **TEST_OTP_PRE** — 读 Trim Fresh Flag + 寄存器 + 漏电
8. **TEST_TRIM_PARAM** — Trim 循环，按物理优先级：BGR_VREF → BGR_IREF → NVM → LDO → OSC → RDAC
   - 子参数顺序：_PRE, _PRE_BIT, _POST_BIT, _POST, _DELTA, _TARGET（最后一行）
9. **TEST_OTP_BURN** — OTP 烧录触发 + 状态 + 回读
10. **TEST_TRIM_POST_ALL** — 烧录后复测所有 Trim 参数
11. **TEST_TRIM_VERIFY** — 深度验证项
12. **TEST_IQ** — Sleep/Standby/Gyro/Active 模式电流
13. **TEST_RDSON** — 功率驱动导通电阻
14. **TEST_VIH_VIL** — 逻辑输入阈值
15. **TEST_VOH_VOL** — 逻辑输出电平
16. **TEST_UVLO** — 欠压锁定阈值 + 迟滞
17. **TEST_EC_FUNCTIONS** — 最大驱动电流 + 保护
18. **TEST_POST_LKG2** — 最终漏电 + DELTA2
19. **TEST_POST_OS** — 最终安全 Open/Short 检查

#### Trim 拆分规则（重要）
- **每个 trim 项目独立一个 function**，不要把所有 trim 放在一个函数里
- 好处：方便单独调试/跳过/定位失败项，每个 trim 有独立 bin 号
- 命名规则：`TRIM_<PARAM_NAME>`，如 TRIM_VBG / TRIM_IBIAS / TRIM_OSC
- 每个 trim function 包含：PRE 测量 → for 循环搜索最优 code → POST 写入最优 code 并复测 → Datalog
- 第一个 trim function（如 TRIM_VBG）负责写入所有固定码（用 for 循环+数组，不要9个重复块）
- PGS 文件中每个 trim 对应独立的 `[FUNCTION]` 块，含 PRE/POST/CODE 三个 PARAM
- trim 顺序必须按物理依赖：VBG → IBIAS → VFB → OSC → FLL → HCL → LCL → ZCD → TDIE

### Step 6: 测试计划覆盖率审计
1. 复制原始 TestPlan 到 output/<ProjectName>_TestPlan_Coverage.xlsx
2. 添加 ATE Test Coverage 列
3. 交叉审计：覆盖=YES（绿底#D9EAD3+深绿字#274E13），未覆盖=NO（橙底#FCE5CD+深棕字#783F04）

### Step 7: test.cpp + PGS 生成
根据测试参数表生成 C++ 源代码和 PGS 文件。

#### ⚠️ test.cpp 生成必须使用多子 agent 分批并行（强制规则）

**为什么要分批**：全量 test.cpp 通常超过 3000 行 / 100KB+，单个 agent 上下文不够、输出会被截断、且无法后续局部修改。

**强制执行规则**：

1. **按 Function 分组拆分**，每组派一个子 agent（`subagent` 工具）并行生成
   - 一个 subagent 负责一组连续的 function（约 3~6 个 function，输出控制在 ≤32000 token）
   - 分组示例（根据实际 Function 数量调整）：
     - Agent A: 公共代码（HardWareCfg + 全局变量 + EnterTestMode + PowerOffAll + DIO_I2Cset）→ `section0_infra.cpp`
     - Agent B: Pre-tests (SITECHECK ~ ILK2_DLK) → `section1_pre_tests.cpp`
     - Agent C: Trim functions (TRIM_VBG ~ TRIM_TDIE) → `section2_trim.cpp`
     - Agent D: Function tests (VIN_UVLO ~ TIMING) → `section3_func_tests.cpp`
     - Agent E: Post-tests (REG_POST ~ OTP_BURN) → `section4_post_tests.cpp`
   - 所有 agent 并行启动（同一条消息内发多个 `subagent` 调用）

2. **每个子 agent 的 prompt 必须包含**：
   - 本组负责的 function 列表 + 每个函数的完整规格（参数名/限值/条件/寄存器配置）
   - 公共依赖代码（全局变量定义、EnterTestMode/PowerOffAll 函数体）作为 context 传入
   - 三段式代码格式要求（输出数组声明 → 内联测试条件 → 统一 Datalog）
   - 编码要求：英文注释、GBK 兼容、不要中文
   - 输出文件名明确指定（如 `section2_trim.cpp`）

3. **子 agent 上下文/输出限制**：
   - 单个 agent 上下文不超过 **128000 token**
   - 单个 agent 输出不超过 **32000 token**
   - 如果某组 function 太多导致超限，继续拆分成更小的子 agent

4. **合并阶段**：所有子 agent 完成后，主 agent 按顺序拼接各 section 文件，生成完整 `test.cpp`

5. **后续修改某个 function**：
   - **不要重写整个 test.cpp**
   - 用 `subagent` 或 `subagent_fork` 派一个子 agent，只改对应 section 文件中的目标函数
   - prompt 中指定：要改哪个文件、哪个函数、改成什么
   - 子 agent 返回修改后的 section 文件内容，主 agent 写回磁盘
   - 如果改动涉及多个 section（如改了全局变量定义影响所有函数），才需要重新派多个 agent

## AMR 与 Leakage 测试模式（重要）

### 核心概念区分

| 测试类型 | 目的 | 电压 | 其他pin状态 | 芯片是否启动 | 测量内容 | 输出单位 |
|---------|------|------|------------|-------------|---------|---------|
| **AMR (Abs Max Rating)** | 应力测试，检测芯片承受极限电压后是否损坏 | DS绝对最大电压(如6V/6.5V) | 全部GND(0V) | 否，仅受压pin有电 | 应力电流(检测短路) | mA |
| **Leakage (漏电)** | 测量每个pin在正常工作电压下的漏电流 | 正常工作电压(如5V/0.45V) | 全部GND(0V) | 否，仅被测pin有电 | 漏电流 | uA |

### AMR 测试规范
1. **每个pin单独加压**：从DS查该pin的Absolute Maximum Rating电压
   - 如 VIN/EN/FB/PG: abs_max=6V → stress=6.0V
   - 如 SW: abs_max=6.5V → stress=6.5V
2. **所有其他pin接GND(0V)**：不能同时给VIN+EN，否则芯片启动，不是AMR测试
3. **不加VIN电源**：AMR不是功能测试，不需要芯片工作
4. **必须测电流**：用MeasureVI+GetMeasResult(MIRET)读取应力电流，短路=大电流=损坏
5. **每个pin测完下电**：测完一个pin后关闭该pin，再测下一个
6. **stress时间**：通常100ms
7. **输出单位mA**：`result = GetMeasResult(i, MIRET) * 1e3`

### AMR 代码模板
```cpp
// --- VIN AMR stress: 6.0V on VIN, all others GND, no chip power ---
VIN_FPVI.Set(FV, 6.0, FPVI10_20V, FPVI10_1A, RELAY_ON);
EN_FOVI.Set(FV, 0, FOVI_5V, FOVI_100UA, RELAY_ON);
PG_FOVI.Set(FV, 0, FOVI_5V, FOVI_100UA, RELAY_ON);
FB_FOVI.Set(FV, 0, FOVI_2V, FOVI_100UA, RELAY_ON);
SW_FPVI.Set(FV, 0, FPVI10_5V, FPVI10_100UA, RELAY_ON);
delay_ms(100);  // 100ms stress
VIN_FPVI.MeasureVI(10, 10);
FOR_EACH_SITE(i, NUM_SITES) if (1)
{
    amr_vin[i] = VIN_FPVI.GetMeasResult(i, MIRET) * 1e3;  // output in mA
}
// Power down VIN before next pin
VIN_FPVI.Set(FV, 0, FPVI10_5V, FPVI10_100UA, RELAY_OFF);
// ... repeat for EN(6.0V), PG(6.0V), FB(6.0V), SW(6.5V) ...
```

### Leakage 测试规范
1. **每个pin单独加正常工作电压**：从DS查各pin的正常工作电压
   - 如 VIN=5.0V, EN=5.0V, SW=5.0V, PG=5.0V, FB=0.45V(VFB)
2. **所有其他pin接GND(0V)**：不能同时给VIN+EN，否则芯片启动
3. **用100uA量程测电流**：漏电流很小(uA级)，需要高精度量程
4. **输出单位uA**：`result = GetMeasResult(i, MIRET) * 1e6`
5. **P2P/Pre/Post/Final四种漏电测试**方法一致，只是时机不同

### Leakage 代码模板
```cpp
// --- VIN leakage: 5.0V on VIN, all others at 0V ---
VIN_FPVI.Set(FV, 5.0, FPVI10_20V, FPVI10_100UA, RELAY_ON);
EN_FOVI.Set(FV, 0, FOVI_5V, FOVI_100UA, RELAY_ON);
PG_FOVI.Set(FV, 0, FOVI_5V, FOVI_100UA, RELAY_ON);
FB_FOVI.Set(FV, 0, FOVI_2V, FOVI_100UA, RELAY_ON);
SW_FPVI.Set(FV, 0, FPVI10_5V, FPVI10_100UA, RELAY_ON);
delay_ms(2);
VIN_FPVI.MeasureVI(5, 10);
FOR_EACH_SITE(i, NUM_SITES) if (1)
{
    ilk_vin[i] = VIN_FPVI.GetMeasResult(i, MIRET) * 1e6;  // output in uA
}
// Switch VIN to 0V before testing EN
VIN_FPVI.Set(FV, 0, FPVI10_5V, FPVI10_100UA, RELAY_ON);
// --- EN leakage: 5.0V on EN, others at 0V ---
EN_FOVI.Set(FV, 5.0, FOVI_5V, FOVI_100UA, RELAY_ON);
// ... repeat for PG(5.0V), FB(0.45V), SW(5.0V) ...
```

### 常见错误（必须避免）
- ❌ AMR和Leakage同时给VIN+EN电压 → 芯片启动，不是stress/leakage测试
- ❌ AMR用统一5.4V → 没查DS，SW的abs_max是6.5V不是6V
- ❌ AMR只给电压不读电流 → 无法检测芯片是否损坏
- ❌ Leakage用0.3V → 不是正常工作电压，测不出真实漏电
- ❌ Leakage用stress电压 → 那是AMR测试，不是Leakage
- ❌ 单位混用 → AMR输出mA，Leakage输出uA
- ❌ 测完一个pin不下电 → 影响下一个pin的测量

## STS8200 vs STS8300 API 对照

| 功能 | STS8200 | STS8300 |
|------|---------|---------|
| 数字通道 | DIO dio(0) | DCM dcm100(100) |
| VI 源 | FOVI(0,"name") / FPVI10 | FOVIe(0,"name") / FPVIe / FXVIe |
| 量程常量 | FOVI_2V, FOVI_5V, FOVI_10V, FOVI_20V / FOVI_100UA, FOVI_10MA, FOVI_100MA, FPVI10_2V, FPVI10_5V, FPVI10_20V / FPVI10_10UA, FPVI10_100UA, FPVI10_1MA, FPVI10_10MA, FPVI10_100MA, FPVI10_1A | FOVIe_10V, FOVIe_100MA |
| ⚠️ 不存在的量程 | FPVI10_5A 和 FPVI10_10V **不存在**，不要使用 | — |
| 继电器 | CBIT128 cbit; cbit.SetOn(K8,-1) | STSCBITeMultiSiteBind(SITE_1,"0,1") |
| 多站绑定 | StsSetModuleToSite(MD_FOVI,SITE_1,0,1,2,3,-1) | Pin Planner 自动生成 |
| I2C (STS8200) | `dio.I2CWriteData(0xAE, reg_addr, data)` / `dio.I2CReadData(0xAE, reg_addr)` / `val = dio.I2CGetReadData(site)` | dcm100.I2CSet() + I2CWriteData() |
| 测量结果宏 | `MVRET`=电压结果, `MIRET`=电流结果, `TRIG_RESULT`=触发位置 | 同 |
| 继电器常量 | `#define K1 1,33,65,97`（base + 32/site，直接用数字） | Pin Planner 通道号 |
| Trim | TREG 类（两系统都支持） | TREG 类 |
| 时序测量 | QTMU_PLUS qtmu0(0) | QTMUe qtmu(0) |
| 继电器常量 | #define K8 8,8+32,8+64,8+96 | Pin Planner 通道号 |

## STS8200 代码模板

### HardWareCfg
```cpp
DUT_API void HardWareCfg()
{
    StsSetModuleToSite(MD_FOVI, SITE_1, 0, 1, 2, 3, -1);
    StsSetModuleToSite(MD_FOVI, SITE_2, 4, 5, 6, 7, -1);
    StsSetModuleToSite(MD_FPVI10, SITE_1, 0, -1);
    StsSetModuleToSite(MD_QTMUPLUS, SITE_1, 0, -1);
}
```

### 测试函数（三段式 + FOR_EACH_SITE）
```cpp
DUT_API int OS(short funcindex, LPCTSTR funclabel)
{
    // Part 1: 参数声明 + 输出数组
    CParam *OS_VIN = StsGetParam(funcindex, "OS_VIN");
    double os_vin[4] = {0};

    // Part 2: 内联测试条件
    VIN_FPVI.Set(FV, 0.5, FPVI10_5V, FPVI10_100MA, RELAY_ON);
    delay_ms(2);
    VIN_FPVI.MeasureVI(5, 10);
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        os_vin[i] = VIN_FPVI.GetMeasResult(i, MVRET);
    }

    // Part 3: Datalog
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        OS_VIN->SetTestResult(i, 0, os_vin[i]);
    }
    PowerOffAll();
    return 0;
}
```

### I2C (STS8200) — DIO API
```cpp
// 初始化 I2C（period, vih, vil, voh, vol）
void DIO_I2Cset(double period = 10e-6, double vih = 1.5, double vil = 0.0,
                double voh = 0.8, double vol = 0.3);
dio.Connect();  // 连接 DIO 通道
// 写寄存器: slave_addr(8bit W), reg_addr, data(单字节)
dio.I2CWriteData(0xAE, 0x00, 0xFF);
// 读寄存器: slave_addr(8bit W), reg_addr → 然后用 I2CGetReadData 取值
dio.I2CReadData(0xAE, 0x00);
BYTE val = (BYTE)(dio.I2CGetReadData(0) & 0xFF);  // site 0
// read-modify-write 模式:
dio.I2CReadData(0xAE, reg);
BYTE cur = (BYTE)(dio.I2CGetReadData(0) & 0xFF);
BYTE newval = (cur & ~mask) | (value & mask);
dio.I2CWriteData(0xAE, reg, newval);
dio.Disconnect();
```

### 三段式代码格式（必须遵守）
每个测试函数必须按三段式组织：
```cpp
DUT_API int XXX(short funcindex, LPCTSTR funclabel)
{
    // Part 1: 参数声明 + 输出数组
    CParam *XXX = StsGetParam(funcindex, "XXX");
    double xxx_val[4] = {0};

    // Part 2: 内联测试条件（继电器、电源、I2C、测量全部 inline，不调用 wrapper）
    // ... relay switching, power up, I2C config, measurement ...

    // Part 3: 统一 Datalog
    FOR_EACH_SITE(i, NUM_SITES) if (1)
    {
        XXX->SetTestResult(i, 0, xxx_val[i]);
    }
    PowerOffAll();
    return 0;
}
```
**规则：不写 wrapper 函数（除 PowerOffAll/EnterTestMode/PowerCycle/DIO_I2Cset），继电器/I2C/AWG/trim 全部 inline**

## STS8300 代码模板

### 测试函数
```cpp
DUT_API int TEST_OS(short funcindex, LPCTSTR funclabel)
{
    CParam *OS_VIN = StsGetParam(funcindex, "OS_VIN");
    fovie0.Set(FV, -100e-6, FOVIe_10V, FOVIe_100MA, FOVIe_RELAY_ON);
    delay_ms(1);
    fovie0.MeasureVI(1, 100, FOVIe_MI_X1, MEAS_NORMAL);
    double result = fovie0.GetMeasResult(SITE, MIRET, 0);
    OS_VIN->SetTestResult(SITE, 0, result);
    fovie0.Set(FV, 0, FOVIe_10V, FOVIe_100MA, FOVIe_RELAY_OFF);
    return 0;
}
```

### I2C (STS8300)
```cpp
dcm100.I2CSet(10000, STS_SITE_NUM, DCM_REG8, "S24_0,S24_16", "S24_1,S24_17");
dcm100.I2CSetPinLevel(5.0, 0, 3.3, 0.8);
dcm100.I2CConnect();
dcm100.I2CWriteData(0xA0, 0xAA, 2, data);
dcm100.I2CDisconnect();
```

### TREG Trim（两系统通用）
```cpp
TREG dut;
dut.init("ProjectName.treg", SITE_NUM, QC_FLAG, DO_TRIM);
TRIM_NODE &trm_node = dut.trim("trm_vbg");
trm_node.pre(sts_result);
trm_node.post(sts_result);
Trim_Params[0]->SetTestResult(SITE, 0, sts_result[SITE]);
Trim_Params[1]->SetTestResult(SITE, 0, trm_node.get_working(SITE));
```

### 测试模式进入（EnterTestMode）— 电源芯片常见
很多电源芯片有测试模式进入序列，需要分析原理图网表确定硬件连接：
```cpp
void EnterTestMode()
{
    // Step 1: 闭合继电器（VIN去耦 + I2C mux复用EN/PG）
    cbit.SetOn(K_VIN_CDEC, K_EN_ROUTE, K_I2C_MUX, -1);
    delay_ms(RELAY_DELAY);
    // Step 2: 先配置 I2C（在 VIN 上电之前连好 DIO）
    DIO_I2Cset(10e-6, 1.5, 0.0, 0.8, 0.3);
    dio.Connect();
    // Step 3: FOVI 上拉源给 EN/PG 供电（通过板上 R7/R9 上拉电阻）
    PULLUP_FOVI.Set(FV, 3.8, FOVI_5V, FOVI_100UA, RELAY_ON);
    // Step 4: VIN 上电到测试电压
    VIN_FPVI.Set(FV, 3.8, FPVI10_20V, FPVI10_1A, RELAY_ON);
    // Step 5: VIN OVP 脉冲到高压，持续 40us，触发测试模式
    VIN_FPVI.Set(FV, 6.0, FPVI10_20V, FPVI10_1A, RELAY_ON);
    delay_us(40);
    // Step 6: VIN 回到测试电压
    VIN_FPVI.Set(FV, 3.8, FPVI10_20V, FPVI10_1A, RELAY_ON);
}
```
**要点：**
- 必须分析原理图网表确定上拉电阻接哪个 FOVI 通道，不能只给 VIN
- I2C 配置必须在 VIN 上电之前完成
- PowerCycle = PowerOffAll + 重新 EnterTestMode（用于 mux 写入后 I2C 被阻断的场景）

### 固定码写入用 for 循环（不要重复块）
```cpp
// 9个固定码写入，用数组+循环，不要写9个重复的 {} 块
BYTE fixed_reg[]  = {0x00, 0x00, 0x00, 0x01, 0x02, 0x04, 0x04, 0x07, 0x07};
BYTE fixed_mask[] = {0x78, 0x06, 0x01, 0x01, 0x07, 0xF0, 0x0E, 0x03, 0x04};
BYTE fixed_val[]  = {0x78, 0x06, 0x01, 0x01, 0x07, 0xF0, 0x0E, 0x03, 0x04};
for (int j = 0; j < 9; j++) {
    dio.I2CReadData(0xAE, fixed_reg[j]);
    BYTE cur = (BYTE)(dio.I2CGetReadData(0) & 0xFF);
    BYTE newval = (cur & ~fixed_mask[j]) | (fixed_val[j] & fixed_mask[j]);
    dio.I2CWriteData(0xAE, fixed_reg[j], newval);
    delay_ms(1);
}
```

### Trim 搜索循环模板（每个 trim 独立 function）
```cpp
DUT_API int TRIM_XXX(short funcindex, LPCTSTR funclabel)
{
    CParam *XXX_PRE  = StsGetParam(funcindex, "XXX_PRE");
    CParam *XXX_POST = StsGetParam(funcindex, "XXX_POST");
    CParam *XXX_CODE = StsGetParam(funcindex, "XXX_CODE");

    double xxx_pre[4], xxx_post[4];
    int best_code = 0;

    // PRE: 默认 code 下测量
    EnterTestMode();
    dio.I2CWriteData(0xAE, 0x08, mux_val);  // 设置 analog/digital mux
    PowerCycle();
    // ... power up, measure, store xxx_pre[] ...

    // FOR LOOP: 搜索最优 code
    double target = xxx;  // 目标值
    double best_err = 999.0;
    for (int c = 0; c < n_codes; c++) {
        EnterTestMode();
        // read-modify-write trim code to register
        dio.I2CReadData(0xAE, reg);
        BYTE cur = (BYTE)(dio.I2CGetReadData(0) & 0xFF);
        BYTE newval = (cur & ~mask) | ((c << shift) & mask);
        dio.I2CWriteData(0xAE, reg, newval);
        // ... PowerCycle, power up, measure, compare with target ...
        if (err < best_err) { best_err = err; best_code = c; }
    }

    // POST: 写入最优 code 并复测
    EnterTestMode();
    // ... write best_code, PowerCycle, measure, store xxx_post[] ...

    // Datalog
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        XXX_PRE->SetTestResult(i, 0, xxx_pre[i]);
        XXX_POST->SetTestResult(i, 0, xxx_post[i]);
        XXX_CODE->SetTestResult(i, 0, (double)best_code);
    }
    PowerOffAll();
    return 0;
}
```

## 编译
- STS8200/8300 均用 Visual Studio（VS2013, PlatformToolset v120）
- Build: Release|Win32 → 生成 .dll
- DLL 必须与 PGS 文件同目录
- PGS 文件在 PGSEdit 或 Programming_UI 中编辑

## 交付物清单
1. output/<ProjectName>.treg — Trim 寄存器配置
2. output/<ProjectName>_PinList_and_ATE_Resource_Table.xlsx — 5Sheet 资源表
3. output/<ProjectName>_Test_Parameters.xlsx — 测试参数表
4. output/<ProjectName>_TestPlan_Coverage.xlsx — 覆盖率审计
5. output/Checklist_Compliance_Report.md — 合规报告
6. output/netlist_<ProjectName>.json — 网表 JSON
7. output/netlist_<ProjectName>.spice — SPICE 网表
8. source/test.cpp — C++ 测试函数实现
9. <ProjectName>.PGS — PGS 测试程序文件

## 编码规范参考

**重要：生成代码前，务必先加载 `ate-program-coding-standard` skill，严格遵循其中的模板。**
该规范从Kefan(17个)和Judson(19个)共36个实际测试程序中提炼，包含：
- HardWareCfg 硬件配置模板
- 每个测试函数的标准写法（OS/Leakage/IQ/RDSON/UV/OCP/频率/Trim/OTP）
- 板卡API（FOVI/FPVI10/DVI400/DIO/CBIT）的完整用法
- STS8200 vs STS8300 差异对比
- 多工位编程要点

## 参考资源
- 原始 skill 与项目案例：从 `CHIP_KNOWLEDGE_SOURCES` 或 `data/knowledge/sources.json` 配置的知识源检索
- STS8200/STS8300 编程手册：放入 `data/knowledge/` 或管理员配置的知识源目录
- Python 自动化脚本：ate_auto_pipeline.py / generate_project_treg.py / generate_ate_test_parameters.py / generate_testplan_coverage.py
- 远程部署（STS8300）：使用部署 skill，并由管理员在运行环境中配置目标主机

## 坑
- **编码**：生成的 .cpp 文件注释必须是英文 + ASCII 字符，不能写中文注释。开发环境（VS2013/PGS Editor）用 GBK 编码打开文件，UTF-8 中文显示为乱码。
- **参数名重名**：整张测试参数表 Param 和 Symbol 必须全局唯一，否则 PGS 加载报错
- **PGS 修改**：只改 symbol/limits/units 只需 Save；增删改测试函数需要 Code 重新生成 + 重编译
- **继电器定义**：STS8200 用 `#define K1 1,33,65,97`（base + 32/site，直接用数字不用表达式）；STS8300 在 Pin Planner 里设
- **trim 顺序**：必须按物理依赖优先级，不能乱序（如 VBG→IBIAS→VFB→OSC→FLL→HCL→LCL→ZCD→TDIE）
- **trim 拆分**：每个 trim 项目独立 function，不要全部放一个函数。方便调试/跳过/定位失败
- **重复 I2C 写入**：固定码写入用数组+for 循环，不要写9个重复的 {} 块
- **FPVI10 量程**：FPVI10_5A 和 FPVI10_10V **不存在**，用 FPVI10_20V 和 FPVI10_1A
- **FOVI 量程**：完整列表 FOVI_2V/FOVI_5V/FOVI_10V/FOVI_20V + FOVI_100UA/FOVI_10MA/FOVI_100MA/FOVI_1A
- **I2C API**：STS8200 DIO 用 `I2CWriteData(0xAE, reg, data)` 单字节写，不是 `I2CWriteData(addr, reg, len, array)`
- **测量宏**：`MVRET`=电压结果，`MIRET`=电流结果，不要混用
- **EnterTestMode**：必须分析原理图网表确定上拉电阻连接，不能只给 VIN 供电。I2C 配置必须在 VIN 上电之前
- **Power Off**：每个 function 结束必须 Power Off，不能遗漏
- **三段式格式**：(1)输出数组声明 (2)内联测试条件 (3)统一 Datalog，不写多余 wrapper
- **TARGET 放最后**：每个 trim function 的 _TARGET 子参数必须在最后一行
- **General Setup**：有 I2C 的测试项都要加 i2c w de04 ad58 //unlock protection 和 i2c w 582c 3fb3 //standby mode
