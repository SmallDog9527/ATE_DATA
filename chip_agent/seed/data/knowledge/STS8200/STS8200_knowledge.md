# STS8200 编程手册知识库（Rev 3.78 蒸馏）

> 来源：AccoTEST STS8200 编程手册 Rev3.78（686页）
> 蒸馏日期：2026-08-08
> 用途：供ChipAgentagent生成STS8200测试程序时参考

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
// 硬件配置 - 在HardWareCfg()中定义所有板卡
void HardWareCfg() {
    DVI400 dvi0(0), dvi1(1);      // 定义DVI400通道
    PVI10A pvi0(0), pvi1(1);      // 定义PVI10A通道
    CBIT128 cbit;                  // 定义CBIT128
    // 工位绑定
    STSSetMultiSite(4);            // 四工位
}
```

## 2. 全局函数

### 2.1 延时
- `delay_ms(int ms)` — 毫秒延时
- `delay_us(int us)` — 微秒延时
- `STSDelayms(double ms)` — 高精度毫秒延时

### 2.2 多工位
- `STSSetMultiSite(int n)` — 设置工位数量（1/2/4）
- `STSCBIT128MultiSiteBind()` — CBIT128工位绑定
- `STSSetSiteStatus(int site, int status)` — 设置工位状态
- `STSGetSiteStatus(int site)` — 获取工位状态
- `STSGetSingleSiteStatus()` — 获取单工位状态
- `BEGIN_SINGLE_SITE()` / `END_SINGLE_SITE()` — 单工位代码块

### 2.3 系统信息
- `STSGetSystemVersion()` — 系统版本
- `STSGetSystemName()` — 系统名称
- `STSGetOperatorID()` — 操作员ID
- `STSGetLotID()` — 批次ID
- `STSGetWaferID()` — Wafer ID
- `STSGetPgsName()` / `STSGetPgsPath()` — PGS程序名/路径

### 2.4 控制函数
- `STSStopProgram()` — 停止测试程序
- `STSStartNewLot()` — 开始新批次
- `EnableFailStop(bool enable)` — 使能失效停止
- `EnableSingleTestSave(bool enable)` — 使能单次测试保存

## 3. 测试参数函数

- `SetTestResult(param, result)` — 设置测试结果
- `SetFinalTestResult(param, result)` — 设置最终测试结果
- `GetTestResult(param)` — 获取测试结果
- `SetResultRemark(param, remark)` — 设置结果备注
- `GetMinLimit(param)` / `GetMaxLimit(param)` — 获取上下限
- `GetConditionsCnt(param)` — 获取条件数量
- `GetTestConditionValue(param, condIdx)` — 获取条件值
- `GetConditionDispName(param, condIdx)` — 获取条件显示名

## 4. 板卡类（VI源表/数字/继电器等）

### 4.1 DVI400（高压VI源，400V范围）
```cpp
DVI400 dvi(0);            // 定义通道0
dvi.Set(voltage, current, range, clamp);  // 设置输出
dvi.SetClamp(clampCurrent);               // 设置箝位电流
dvi.MeasureVI(measMode);                  // 测量
dvi.GetMeasResult(result);                // 获取结果
dvi.SetRiseTime(time);                    // 设置上升时间
```

### 4.2 PVI10A（精密VI源，10A范围）
```cpp
PVI10A pvi(0);
pvi.Set(voltage, current, range, clamp);
pvi.SetClamp(clampCurrent);
pvi.MeasureVI(measMode);
pvi.GetMeasResult(result);
pvi.SetRiseTime(time);
```

### 4.3 OVI40（通用VI源，40V范围）
```cpp
OVI40 ovi(0);
ovi.Set(voltage, current, range, clamp);
ovi.SetClamp(clampCurrent);
ovi.MeasureVI(measMode);
ovi.GetMeasResult(result);
```

### 4.4 CBIT128（128通道继电器控制）
```cpp
CBIT128 cbit;
cbit.Init();
cbit.SetOn();              // 上电
cbit.SetCBITOn(bit);       // 打开继电器bit
cbit.SetCBITOff(bit);      // 关闭继电器bit
cbit.GetBYTEStatus(byte);  // 获取字节状态
cbit.SetDutPower(state);   // 设置DUT电源
```
> 注意：CBIT128不使用STSSetMultiSite绑定，使用STSCBIT128MultiSiteBind

### 4.5 ACSM_PLUS（交流源测量）
```cpp
ACSM_PLUS acsm;
acsm.Init();
acsm.ACS(...);   // 交流源设置
acsm.ACM(...);   // 交流测量
```

### 4.6 QTMU_PLUS（时间测量单元）
```cpp
QTMU_PLUS qtmu;
qtmu.Init();
qtmu.Connect(channel);
qtmu.SetStartInput(...);
qtmu.SetStopInput(...);
qtmu.SetStartTrigger(...);
qtmu.SetStopTrigger(...);
qtmu.SelectArm();
qtmu.SetTimeOut(timeout);
qtmu.ChannelSetup(...);
```

### 4.7 HSD（高速数字通道）
```cpp
HSD hsd(logicNo);    // logicNo: 0~15
hsd.Init();
hsd.SetChannel(...);
hsd.SetEdgeTrig(...);
hsd.SetNEdgeTrig(...);
hsd.SetPulseTrig(...);
hsd.SetSlopeTrig(...);
hsd.SetInterLeave(...);
hsd.StartCapture(...);
hsd.WaitFinish();
hsd.BlockRead(...);
hsd.GetMeasure(...);
```

### 4.8 DIO_PLUS / DIO_V3（数字IO）
```cpp
DIO_PLUS dio;
dio.Init();
// I2C相关
dio.I2CWrite(...);
dio.I2CRead(...);
// SPI相关
dio.SPIWrite(...);
dio.SPIRead(...);
```

### 4.9 AWG（任意波形发生器，浮动源）
```cpp
AWG awg;
awg.SetFrequency(freq);
awg.SetAmplitude(amp);
awg.SetOffset(offset);
awg.Run();
awg.Stop();
```

### 4.10 FPVI10 / FOVI100 / QVM / HVI1K（其他VI源）
- FPVI10: 浮动精密VI源
- FOVI100: 浮动高压VI源
- QVM: 高速测量单元
- HVI1K: 高压源（1000V）

## 5. TRM（修调模块）
```cpp
CTrm trm;
trm.Init();
trm.Trim(...);
trm.ConnectPower();
trm.ConnectRelay();
```

## 6. ZMU（Z轴测量单元）
```cpp
ZMU zmu;
zmu.Measure(...);
zmu.GetMeasResult(result);
zmu.Disconnect();
zmu.KelvinCheck();
zmu.GetKelvinCheckResult();
```

## 7. DVX900（器件验证扩展）
```cpp
DVX900 dvx;
dvx.Init();
dvx.SetPortRelay(...);
dvx.KelvinCheck();
dvx.PreCheck();
dvx.DVXConfig(...);
dvx.EnableMeasure(...);
dvx.GetMeasResult(result);
dvx.SetDUTPower(state);
```

## 8. UIS200（电感/UIS测试）
```cpp
UIS200 uis;
uis.Init();
uis.PortSelect(port);
uis.PeakISet(...);
uis.GateOnSet(...);
uis.Measure(...);
uis.GetMeasResult(result);
uis.OpenShortCheck();
uis.VDDCheck();
uis.InductanceCheck();
uis.KelvinCheck();
uis.LeakageCheck();
```

## 9. HVDC（高压直流源）
```cpp
HVDC hvdc;
hvdc.Init();
hvdc.Config(...);
hvdc.Meas();
hvdc.GetMeasResult(result);
hvdc.SetOn();
hvdc.SetCBITOn(bit);
```

## 10. HVI20（高压脉冲VI源）
```cpp
HVI20 hvi;
hvi.Init();
hvi.Set(voltage, current);
hvi.SetClamp(clamp);
hvi.MeasureVI(mode);
hvi.GetMeasResult(result);
hvi.Pulse(...);
hvi.AwgLoader(...);
hvi.AwgSelect(...);
hvi.AwgRun();
hvi.SetMeasVTrig(...);
hvi.SetMeasITrig(...);
```

## 11. 平台模块
### 11.1 PIM (INF/FGD/HVDP)
### 11.2 AXE (AXE_INF/HPU200/AXE_DC/DTU2K/AXE_PLUS_CBIT)

## 12. 数据分析算法库
- `STSInitArray(array, size, value)` — 初始化数组
- `STSAverage(array, size)` — 平均值
- `STSRootMeanSquare(array, size)` — 均方根
- `STSMovAvg(array, size, window)` — 移动平均
- `STSVariance(array, size)` — 方差
- `STSStandardDeviation(array, size)` — 标准差
- `STSFindMaxValueAndPos(array, size)` — 最大值及位置
- `STSFindMinValueAndPos(array, size)` — 最小值及位置
- `STSGetFFTData(array, size)` — FFT变换
- `STSLeastSquareLinearFitting(...)` — 最小二乘线性拟合
- `STSSort(array, size, order)` — 排序
- `STSPATLimit(...)` — PAT限值
- `STSCalculateADCIndicator(...)` — ADC指标计算

## 13. STDF存储
- `STSCBSetSTDInfo(...)` — 设置STDF信息
- `STSCBSetGDRInfo(...)` — 设置GDR信息
- `STSCBGetSTDInfo(...)` — 获取STDF信息

## 14. 卡控功能
### 14.1 良率卡控 (SYL)
- `STSCBSetSYLDiffData(...)` — 设置良率差异数据
- `STSCBSetContinueFailStopSetting(...)` — 连续失效停止
- `STSCBGetSiteDUTCount()` — 工位DUT计数

### 14.2 分档卡控 (SBL)
- `STSCBSetSBLSetting(...)` — 设置SBL参数
- `STSCBSBLEnable(bool)` — 使能SBL
- `STSCBGetSBLCount()` — 获取SBL计数
- `STSCBGetSBLYieldInfo()` — SBL良率信息

### 14.3 参数卡控 (SPL)
- `STSCBSPLEnable(bool)` — 使能SPL
- `STSCBSetSPLSetting(...)` — 设置SPL参数
- `STSCBGetSPLYieldInfo()` — SPL良率信息
