---
name: coding-standard
description: 编程参考-编码规范
---

---
name: ate-program-coding-standard
trigger: 生成或修改STS8200/STS8300测试程序时，参考Kefan/Judson的实际代码风格
description: 从Kefan和Judson共36个实际测试程序提炼的编码规范，含HardWareCfg/测试函数/板卡API模板。
keywords: STS8200, STS8300, Kefan, Judson, 测试程序, 编码规范, test.cpp, HardWareCfg, DVI400, FOVI, FPVI, CBIT, PGS
---

# ATE 测试程序编码规范（基于 Kefan & Judson 实际代码）

> 来源：Kefan (17个程序: HL5075WL01/HL5075WL04/HL5095KAWL01/HL5095KCWL01/HL5095KCWL01F/HL7710/HL8518/HL85214/HL85875/HL9800A/IP601) + Judson (19个程序: HL5280T/HL5301/HL7227/HL7501WK/HL7593WL02/HL8261/HL85203/HL9510SC06/HL9550/HL9552/HL9554/HL9750SC)

## 1. 文件头注释

```cpp
// HL850L
// TESTER:STS8200
// CONFIG:4*FPVI_PLUS+6*FOVI+1*DIO+1*CBIT+1*QTMU
// HL850L_101KH_A00_V01→HL850L_101KH_A00_V02
// 1 修改ILIM_5V_PRE min limit 1→0.5uA
// 2 优化测试时间 2.5S→1.7S (8SITES)
```

**要点：** 第一行芯片型号，第二行测试机台，第三行硬件配置，后续版本变更记录。

## 2. 硬件配置 (HardWareCfg)

```cpp
void HardWareCfg()
{
    STSEnableCfgCheck();
    STSSetMultiSite(8);
    // STS8200: MD_FOVI / MD_FPVI10 / MD_DIO / MD_CBIT / MD_QTMU / MD_DVI400
    StsSetModuleToSite(MD_FOVI, SITE_1, 0, 1, 2, 3, 32, 33, -1);
    StsSetModuleToSite(MD_FPVI10, SITE_1, 0, 1, -1);
    StsSetModuleToSite(MD_DIO, SITE_1, 0, -1);
    StsSetModuleToSite(MD_CBIT, SITE_1, 0, 1, 2, 3, -1);
    // STS8300: MD_FOVIe / MD_FPVIe / MD_CBITe / MD_DCM_PLUS / MD_HPSM / MD_QTMUe
}
```

**板卡类型：**
| 平台 | VI源 | 精密VI | 继电器 | 数字 | 时间 | 高压 |
|------|------|--------|--------|------|------|------|
| STS8200 | FOVI | FPVI10 | CBIT | DIO | QTMU | DVI400 |
| STS8300 | FOVIe | FPVIe | CBITe | DIOe | QTMUe | DCM_PLUS/HPSM |

## 3. 全局变量与板卡命名

```cpp
// 命名规范：功能名_板卡类型+通道号
FOVI VIN_FOVI0(0);       // 输入电压
FOVI EN_FOVI2(2);        // 使能
FOVI ILIM_FOVI3(3);      // 限流
FPVI10 OUT_FPVI0(0);     // 输出
DIO dio(0);
CBIT cbit(0);
QTMU qtmu0(0);

#define NUM_SITES 8
#define RELAY_DELAY 2
```

## 4. 测试流程函数

### 4.1 InitBeforeTestFlow — 初始化
```cpp
void InitBeforeTestFlow()
{
    DIO_I2Cset(10e-6, 1.5, 0.0, 0.8, 0.3);  // (slew_rate, VIH, VIL, VOH, VOL)
    dio.LoadPatternWithLabel("00000000", "z1");
    VIN_FOVI0.Set(FV, 0, FOVI_20V, FOVI_10MA, RELAY_ON);
}
```

### 4.2 InitAfterTestFlow — 测试后清理
```cpp
void InitAfterTestFlow()
{
    qtmu0.Disconnect(); dio.Disconnect(); cbit.SetOn(K9, -1);
}
```

### 4.3 SetupFailSite — 失败工位设置
```cpp
void SetupFailSite()
{
    OUT_FPVI0.Set(FV, 0, FPVI10_20V, FPVI10_100MA, RELAY_ON);
}
```

## 5. 测试函数标准模板

### 5.1 OS (Open/Short) 测试
```cpp
int OS_TEST(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    CParam *OS_VIN_GND = StsGetParam(funcindex, "OS_VIN_GND");
    // }}AFX_STS_PARAM_PROTOTYPES
    double os_vin[8];
    cbit.SetOn(K13, -1); delay_ms(2);
    VIN_FOVI0.Set(FV, 0, FOVI_5V, FOVI_10MA, RELAY_ON); delay_ms(5);
    VIN_FOVI0.Set(FI, -1e-3, FOVI_5V, FOVI_10MA, RELAY_ON); delay_ms(1);
    VIN_FOVI0.MeasureVI(20, 10);
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        os_vin[i] = VIN_FOVI0.GetMeasResult(i, MVRET);
    }
    VIN_FOVI0.Set(FI, 0, FOVI_5V, FOVI_10MA, RELAY_ON);
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        if (os_vin[i] > OS_VIN_GND->judge_l && os_vin[i] < OS_VIN_GND->judge_h)
            StsSetTestResult(i, 0, os_vin[i]);
        else StsSetTestResult(i, 0, -999.0);
    }
    cbit.SetOn(-1);
    return 0;
}
```

### 5.2 Leakage 测试
```cpp
int P2P_LEAKAGE(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    CParam *P2P_LEAK1_VIN = StsGetParam(funcindex, "P2P_LEAK1_VIN");
    // }}AFX_STS_PARAM_PROTOTYPES
    double leak_vin[8];
    VIN_FOVI0.Set(FV, 0.3, FOVI_2V, FOVI_1MA, RELAY_ON);
    VIN_FOVI0.Set(FV, 0.3, FOVI_2V, FOVI_100UA, RELAY_ON); delay_ms(2);
    VIN_FOVI0.MeasureVI(10, 10);
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        leak_vin[i] = VIN_FOVI0.GetMeasResult(i, MIRET);
        StsSetTestResult(i, 0, leak_vin[i]);
    }
    return 0;
}
```

### 5.3 IQ (静态电流) 测试
```cpp
int IQ_TEST(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    CParam *IQ = StsGetParam(funcindex, "IQ");
    // }}AFX_STS_PARAM_PROTOTYPES
    double iq[8];
    cbit.SetOn(K5, -1); delay_ms(2);
    VIN_FOVI0.Set(FV, VIN_Ver, FOVI_20V, FOVI_1MA, RELAY_ON, 0.5); delay_ms(2);
    EN_FOVI2.Set(FV, 1.8, FOVI_5V, FOVI_10MA, RELAY_ON, 0.5);
    VIN_FOVI0.Set(FV, VIN_Ver, FOVI_20V, FOVI_100UA, RELAY_ON);
    VIN_FOVI0.MeasureVI(50, 10);
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        iq[i] = VIN_FOVI0.GetMeasResult(i, MIRET);
    }
    EN_FOVI2.Set(FV, 0, FOVI_5V, FOVI_10MA, RELAY_OFF);
    VIN_FOVI0.Set(FV, 0, FOVI_20V, FOVI_100MA, RELAY_ON);
    cbit.SetOn(-1);
    FOR_EACH_SITE(i, NUM_SITES) if (1) StsSetTestResult(i, 0, iq[i]);
    return 0;
}
```

### 5.4 RDSON 测试
```cpp
int RDSON_TEST(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    CParam *RDSON_5V = StsGetParam(funcindex, "RDSON_5V");
    // }}AFX_STS_PARAM_PROTOTYPES
    double rdson[8];
    cbit.SetOn(K3, K11, K8, -1); delay_ms(2);
    VIN_FOVI0.Set(FV, 5.0, FOVI_10V, FOVI_1MA, RELAY_ON, 1); delay_ms(1);
    EN_FOVI2.Set(FV, 1.8, FOVI_2V, FOVI_10MA, RELAY_ON);
    OUT_FPVI0.Set(FI, -1, FPVI10_5V, FPVI10_1A, RELAY_ON, 0.5); delay_ms(2);
    OUT_FPVI0.MeasureVI(50, 10);
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        rdson[i] = OUT_FPVI0.GetMeasResult(i, MVRET) / 1.0;
        StsSetTestResult(i, 0, rdson[i]);
    }
    OUT_FPVI0.Set(FI, 0, FPVI10_5V, FPVI10_1A, RELAY_ON);
    return 0;
}
```

## 6. 板卡API速查

### FOVI (STS8200) / FOVIe (STS8300)
```cpp
FOVI.Set(FV, voltage, range, current_limit, RELAY_ON/OFF, [slew_rate]);
FOVI.Set(FI, current, range, voltage_limit, RELAY_ON/OFF);
FOVI.MeasureVI(settling_ms, samples);
double v = FOVI.GetMeasResult(site, MVRET);
double i = FOVI.GetMeasResult(site, MIRET);
// 量程: FOVI_2V/5V/10V/20V, FOVI_1MA/10MA/100MA/1A
```

### FPVI10 (STS8200) / FPVIe (STS8300)
```cpp
FPVI10.Set(FV, voltage, range, current_limit, RELAY_ON/OFF, [slew_rate]);
FPVI10.Set(FI, current, range, voltage_limit, RELAY_ON/OFF);
FPVI10.MeasureVI(settling_ms, samples);
// 量程: FPVI10_2V/5V/20V, FPVI10_10UA/100UA/1MA/10MA/100MA/1A
```

### DVI400 (STS8200)
```cpp
DVI400 dvi(0);
dvi.Set(FV, voltage, DVI400_20V/40V, DVI400_400MA/2A/10A, RELAY_ON);
dvi.MeasureVI(settling_ms, samples);
// 量程: DVI400_20V/40V, DVI400_400MA/2A/10A
```

### DIO + CBIT
```cpp
dio.Connect(); dio.SetVIH(VIH); dio.SetVIL(VIL);
dio.LoadPatternWithLabel("00000000", "label");
dio.I2CWriteData(i2c_addr, reg, data);
dio.I2CReadData(i2c_addr, reg, &data);
cbit.SetOn(K1, K3, -1);  // 闭合继电器
cbit.SetOn(-1);           // 断开所有
```

## 7. 常用测试模式

| 测试类型 | 函数名 | 板卡 | 说明 |
|---------|--------|------|------|
| Open/Short | OS_TEST | FOVI+CBIT | 小电流测电压 |
| Leakage | P2P_LEAKAGE | FOVI+FPVI | 加压测漏电流 |
| 静态电流 | IQ_TEST | FOVI+FPVI | 测VIN电流 |
| 导通电阻 | RDSON_TEST | FOVI+FPVI | 拉电流测压降 |
| UV/OV | UV_TEST | FOVI+CBIT | 扫描电压找阈值 |
| OCP | OCP_LIMIT | FOVI+FPVI | 拉电流找保护点 |
| 频率 | FREQ_TEST | QTMU | 测开关频率 |
| 使能 | VTH_EN_TEST | FOVI | 扫描EN电压 |
| Trim | TRIM_BG | FOVI+DIO | I2C写Trim值 |
| OTP | OTP_READ | FOVI+DIO | 读/写OTP熔丝 |
| 温度 | PTAT_OT | FOVI | 测温度补偿电压 |

## 8. 多工位要点

```cpp
#define NUM_SITES 8
FOR_EACH_SITE(i, NUM_SITES) if (1) {
    result[i] = board.GetMeasResult(i, MVRET);
    StsSetTestResult(i, 0, result[i]);
}
```

## 9. 版本管理

- 每次修改在文件头添加版本记录
- 版本号：`芯片型号_版本号_A00_Vxx`（如 `HL850L_101KH_A00_V01`）
- 文件命名：`test.cpp` 或 `芯片型号_版本号.cpp`

## 10. STS8200 vs STS8300 差异

| 项目 | STS8200 | STS8300 |
|------|---------|---------|
| VI源 | FOVI, FPVI10, DVI400 | FOVIe, FPVIe, DCM_PLUS |
| 模块ID | MD_FOVI, MD_FPVI10 | MD_FOVIe, MD_FPVIe |
| 继电器 | CBIT | CBITe |
| 时间 | QTMU | QTMUe |
| 高压/大电流 | DVI400 | DCM_PLUS, HPSM |
| API | 相同函数名，不同板卡类 | 相同函数名，不同板卡类 |