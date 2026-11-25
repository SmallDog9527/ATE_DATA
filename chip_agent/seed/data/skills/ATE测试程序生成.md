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

#### 标准测试流程（19步，每个 Function 以 Power Off 结尾）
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

### Step 6: 测试计划覆盖率审计
1. 复制原始 TestPlan 到 output/<ProjectName>_TestPlan_Coverage.xlsx
2. 添加 ATE Test Coverage 列
3. 交叉审计：覆盖=YES（绿底#D9EAD3+深绿字#274E13），未覆盖=NO（橙底#FCE5CD+深棕字#783F04）

### Step 7: test.cpp + PGS 生成
根据测试参数表生成 C++ 源代码和 PGS 文件。

## STS8200 vs STS8300 API 对照

| 功能 | STS8200 | STS8300 |
|------|---------|---------|
| 数字通道 | DIO dio(0) | DCM dcm100(100) |
| VI 源 | FOVI(0,"name") / FPVI10 | FOVIe(0,"name") / FPVIe / FXVIe |
| 量程常量 | FOVI_10V, FOVI_100MA | FOVIe_10V, FOVIe_100MA |
| 继电器 | CBIT128 cbit; cbit.SetOn(K8,-1) | STSCBITeMultiSiteBind(SITE_1,"0,1") |
| 多站绑定 | StsSetModuleToSite(MD_FOVI,SITE_1,0,1,2,3,-1) | Pin Planner 自动生成 |
| I2C | DIO_I2Cset() + dio.I2CWriteData() | dcm100.I2CSet() + I2CWriteData() |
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

### 测试函数
```cpp
DUT_API int TEST_OS(short funcindex, LPCTSTR funclabel)
{
    CParam *OS_VIN = StsGetParam(funcindex, "OS_VIN");
    VIN_FOVI0.Set(FV, -100e-6, FOVI_10V, FOVI_100MA, RELAY_ON);
    delay_ms(1);
    VIN_FOVI0.MeasureVI(1, 100, MI_X1, MEAS_NORMAL);
    double result = VIN_FOVI0.GetMeasResult(SITE, MIRET, 0);
    OS_VIN->SetTestResult(SITE, 0, result);
    VIN_FOVI0.Set(FV, 0, FOVI_10V, FOVI_100MA, RELAY_OFF);
    return 0;
}
```

### I2C (STS8200)
```cpp
void DIO_I2Cset(double period, double vih, double vil, double voh, double vol);
dio.I2CWriteData(slave_addr, reg_addr, data_len, data_array);
ULONG val = dio.I2CGetReadData(SITE, 0);
```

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
- 原始 skill 与项目案例：从 `CHIP_KNOWLEDGE_SOURCES` 或管理员配置的知识源目录检索
- STS8200/STS8300 编程手册：放入 `data/knowledge/` 或管理员配置的知识源目录
- Python 自动化脚本：ate_auto_pipeline.py / generate_project_treg.py / generate_ate_test_parameters.py / generate_testplan_coverage.py
- 远程部署（STS8300）：使用部署 skill，并由管理员在运行环境中配置目标主机

## 坑
- **编码**：生成的 .cpp 文件注释必须是英文 + ASCII 字符，不能写中文注释。开发环境（VS2013/PGS Editor）用 GBK 编码打开文件，UTF-8 中文显示为乱码。
- **参数名重名**：整张测试参数表 Param 和 Symbol 必须全局唯一，否则 PGS 加载报错
- **PGS 修改**：只改 symbol/limits/units 只需 Save；增删改测试函数需要 Code 重新生成 + 重编译
- **继电器定义**：STS8200 用 #define K8 8,8+32,8+64,8+96（多站点偏移 32）；STS8300 在 Pin Planner 里设
- **trim 顺序**：必须按物理优先级 BGR_VREF→BGR_IREF→NVM→LDO→OSC→RDAC，不能乱序
- **TARGET 放最后**：每个 trim function 的 _TARGET 子参数必须在最后一行
- **Power Off**：每个 function 结束必须 Power Off，不能遗漏
- **General Setup**：有 I2C 的测试项都要加 i2c w de04 ad58 //unlock protection 和 i2c w 582c 3fb3 //standby mode
