# STS8300 编程手册知识库（Rev 2.1.26 蒸馏）

> 来源：AccoTEST STS8300 编程手册 Rev2.1.26（868页）
> 蒸馏日期：2026-08-08
> 用途：供ChipAgentagent生成STS8300测试程序时参考

## 1. 程序框架（必须实现的回调函数）

| 函数 | 说明 |
|------|------|
| `HardWareCfg()` | 硬件配置回调，定义板卡、通道绑定 |
| `InitBeforeTestFlow()` | 测试流程前初始化 |
| `InitAfterTestFlow()` | 测试流程后初始化 |
| `UserInitAfterLoad()` | 程序加载后用户初始化 |
| `UserLoad()` | 程序加载时调用 |
| `UserExit()` | 程序退出时调用 |
| `OnSot()` | SOT（Start of Test）事件 |
| `SetupFailSite()` | 设置失效工位 |
| `BinOutDut()` | DUT分档输出 |
| `OnNewLot()` | 新批次事件 |
| `OnWaferEnd()` | Wafer结束事件 |

### 框架示例
```cpp
void HardWareCfg() {
    // STS8300使用e系列板卡
    FPVIe fpvi(0);       // 浮动精密VI源
    FOVIe fovi(0);       // 浮动高压VI源
    HVIe hvi(0);         // 高压VI源
    CBITe cbit;           // 继电器
    STSSetMultiSiteBind(4); // 四工位绑定
}
```

## 2. 全局函数

### 2.1 延时
- `delay_ms(int ms)` — 毫秒延时
- `delay_us(int us)` — 微秒延时

### 2.2 多工位（STS8300增强版）
- `STSSetMultiSiteBind(...)` — 工位绑定（8300新接口）
- `STSCBITeMultiSiteBind(...)` — CBITe工位绑定
- `STSSetMultiSiteBindEx(...)` — 扩展工位绑定
- `STSSetSiteStatus(int site, int status)` — 设置工位状态
- `STSGetSiteStatus(int site)` — 获取工位状态
- `STSSetSiteStatusEx(...)` — 扩展工位状态（8300新增）
- `STSGetSiteStatusEx(...)` — 获取扩展工位状态
- `BEGIN_SINGLE_SITE()` / `END_SINGLE_SITE()` — 单工位代码块
- `STSTArming(...)` — 硬件Arming（8300新增）

### 2.3 系统信息
- `STSGetSystemVersion()` — 系统版本
- `STSGetSystemName()` — 系统名称
- `STSGetTesterID()` — 测试机ID
- `STSGetOperatorID()` — 操作员ID
- `STSGetLotID()` — 批次ID
- `STSGetWaferID()` — Wafer ID
- `STSGetTHBInfo(...)` — THB信息（8300新增）

### 2.4 控制函数
- `STSStopProgram()` — 停止测试程序
- `STSStartNewLot()` — 开始新批次
- `EnableFailStop(bool enable)` — 使能失效停止
- `EnableSingleTestSave(bool enable)` — 使能单次测试保存

## 3. 测试参数函数
（与STS8200一致）
- `SetTestResult(param, result)` — 设置测试结果
- `SetFinalTestResult(param, result)` — 设置最终测试结果
- `GetTestResult(param)` — 获取测试结果
- `GetMinLimit(param)` / `GetMaxLimit(param)` — 获取上下限
- `GetTestConditionValue(param, condIdx)` — 获取条件值

## 4. 软件示波器（8300增强）
- `STSSetSoftViewerData(...)` — 设置软件示波器数据
- `STSSetSoftViewerData2(...)` — 扩展设置
- `STSClearSoftViewerData()` — 清除数据
- `STSClearAllSoftViewerData()` — 清除所有数据
- `STSSetSoftViewerMegaData(...)` — 大数据量设置

## 5. 板卡类

### 5.1 CBITe（继电器控制，8300版）
```cpp
CBITe cbit;
cbit.Init();
cbit.SetOn();
cbit.SetCbiteOn(bit);
cbit.SetCbiteOff(bit);
cbit.GetCbiteStatus(bit);
cbit.SetDutPower(state);
cbit.GetDutPowerStatus();
```

### 5.2 QTMUe（时间测量单元，8300版）
```cpp
QTMUe qtmu;
qtmu.Connect(channel);
qtmu.SetInSource(...);
qtmu.SetMatrix(...);
qtmu.Start();
qtmu.Stop();
qtmu.SetArm();
qtmu.StopArm();
```

### 5.3 DCM / DCM400（数字通道模块）
```cpp
DCM dcm;
// DCM相关函数
// I2C相关函数

DCM400 dcm400;
// DCM400相关函数
// 协议相关函数（SPI/I2C等）
```

### 5.4 HSD（高速数字通道，8300版）
```cpp
HSD hsd;
hsd.Init();
hsd.SetChannel(...);
hsd.SetEdgeTrig(...);
hsd.SetNEdgeTrig(...);
hsd.SetPulseTrig(...);
hsd.SetSlopeTrig(...);
hsd.SetTrigPropety(...);
hsd.SetInterLeave(...);
hsd.StartCapture(...);
hsd.WaitFinish();
hsd.BlockRead(...);
hsd.GetMeasure(...);
```

### 5.5 ACSe（交流源，8300版）
```cpp
ACSe acse;
acse.Connect();
acse.Disconnect();
acse.Enable();
acse.Disable();
acse.DualToneEnable();
acse.DualToneDisable();
acse.Config(...);
acse.SineConfig(...);
acse.RampConfig(...);
acse.SquareConfig(...);
acse.DiffConfig(...);
acse.AwgLoader(...);
acse.AwgSelect(...);
acse.AwgRun();
acse.AwgStop();
acse.AwgClear();
acse.ACMeasConnect();
acse.ACMeasDisconnect();
acse.MeasureLADC();
acse.MeasureHADC();
acse.GetMeasResult(result);
acse.SetMeasTrig(...);
acse.StartFFT(...);
acse.GetFFTResult(...);
```

### 5.6 HPSM / HPSM_PLUS（高压开关矩阵）
```cpp
HPSM hpsm;
hpsm.SetMatrix(...);
hpsm.Set(...);
hpsm.SetSyn(...);
hpsm.MeasureV();
hpsm.GetMeasVResult(result);
hpsm.BlockReadV(...);
hpsm.SetHVMeterRelay(...);
hpsm.MeasureHV();

HPSM_PLUS hpsm2;
hpsm2.SetMatrix(...);
hpsm2.Set(...);
hpsm2.SetSyn(...);
hpsm2.CompSet(...);
hpsm2.MeasureV();
hpsm2.GetMeasVResult(result);
hpsm2.BlockReadV(...);
hpsm2.AwgLoader(...);
```

### 5.7 XTMU_PLUS（扩展时间测量）
```cpp
XTMU_PLUS xtmu;
// TMU子模块
// QHSD子模块
// 公共函数
```

### 5.8 VI源表（e系列，8300核心板卡）

#### FPVIe（浮动精密VI源）
```cpp
FPVIe fpvi(0);
fpvi.Set(...);
fpvi.SetClamp(...);
fpvi.MeasureVI(...);
fpvi.GetMeasResult(result);
```

#### FOVIe（浮动高压VI源）
```cpp
FOVIe fovi(0);
fovi.Set(...);
fovi.SetClamp(...);
fovi.MeasureVI(...);
fovi.GetMeasResult(result);
```

#### HVIe（高压VI源）
```cpp
HVIe hvi(0);
hvi.Set(...);
hvi.SetClamp(...);
hvi.MeasureVI(...);
hvi.GetMeasResult(result);
hvi.AwgLoader(...);
hvi.AwgSelect(...);
hvi.AwgRun();
hvi.SetMeasVTrig(...);
hvi.MeasureHV(...);
hvi.GetMeasHVResult(result);
hvi.SetMeasHVTrig(...);
```

#### HPVIe（高压精密VI源）
```cpp
HPVIe hpvi(0);
// 类似FPVIe但高压版本
```

#### QVMe（高速测量VI源）
```cpp
QVMe qvm(0);
// 高速测量
```

#### FXVIe / FXVIe_PLUS（快速VI源）
```cpp
FXVIe fxvi(0);
// 快速VI源
FXVIe_PLUS fxvi_plus(0);
// 增强版
```

### 5.9 AWG / ACM / ACM200（任意波形/交流测量）
```cpp
AWG awg;
awg.SetFrequency(freq);
awg.SetAmplitude(amp);
awg.Run();
awg.Stop();

ACM acm;
acm.Connect();
acm.Measure(...);
acm.GetMeasResult(result);

ACM200 acm200;
// 增强版交流测量
```

## 6. 数据分析算法库
（与STS8200一致）
- `STSInitArray()`, `STSAverage()`, `STSRootMeanSquare()`
- `STSMovAvg()`, `STSVariance()`, `STSStandardDeviation()`
- `STSFindMaxValueAndPos()`, `STSFindMinValueAndPos()`
- `STSGetFFTData()`, `STSGetFFTAmplitudeData()`
- `STSLeastSquareLinearFitting()`, `STSSort()`
- `STSCalculateADCIndicator()`

## 7. STDF存储
- `STSCBSetSTDInfo(...)`, `STSCBSetGDRInfo(...)`, `STSCBGetSTDInfo(...)`

## 8. 卡控功能
### 8.1 良率卡控 (SYL)
- `STSCBSetSYLDiffData(...)`, `STSCBGetSiteDUTCount()`

### 8.2 分档卡控 (SBL)
- `STSCBSetSBLSetting(...)`, `STSCBSBLEnable(bool)`
- `STSCBGetSBLCount()`, `STSCBGetSBLYieldInfo()`

### 8.3 参数卡控 (SPL)
- `STSCBSPLEnable(bool)`, `STSCBSetSPLSetting(...)`

## 9. 硬同步功能（8300特有）
- 硬同步相关函数，用于多工位精确同步测试

## 10. 进阶功能（8300新增）
- 进阶功能应用函数
- 特殊校准日期检查 `STSSetSpecialCalDateCheck()`

## 11. STS8200 vs STS8300 关键差异

| 特性 | STS8200 | STS8300 |
|------|---------|---------|
| 板卡命名 | DVI400/PVI10A/OVI40 | FPVIe/FOVIe/HVIe/HPVIe/QVMe/FXVIe |
| 继电器 | CBIT128 | CBITe |
| 交流源 | ACSM_PLUS | ACSe |
| 时间测量 | QTMU_PLUS | QTMUe/XTMU_PLUS |
| 数字通道 | DIO_PLUS/DIO_V3 | DCM/DCM400 |
| 工位绑定 | STSSetMultiSite | STSSetMultiSiteBind/Ex |
| 高压开关 | 无独立模块 | HPSM/HPSM_PLUS |
| 硬同步 | 无 | 有 |
| 软件示波器 | 基础 | 增强（MegaData） |
| Arming | 无 | STSTArming |
| 站位状态 | STSSetSiteStatus | STSSetSiteStatus + Ex版本 |

## 12. 编程范例参考

### 12.1 基本VI源测试
```cpp
void test_volt(void) {
    FPVIe dvi(0);
    dvi.Set(5.0, 0.1, 1, 0.05);  // 5V, 100mA, range=1, clamp=50mA
    delay_ms(10);
    dvi.MeasureVI(0);
    double result[4];
    dvi.GetMeasResult(result);
    SetTestResult(0, result[0]);
}
```

### 12.2 多工位测试
```cpp
void HardWareCfg() {
    STSSetMultiSiteBind(4);  // 四工位
    // 每个工位绑定通道
}

void test_all_sites(void) {
    BEGIN_SINGLE_SITE()
    // 单工位测试代码
    END_SINGLE_SITE()
}
```
