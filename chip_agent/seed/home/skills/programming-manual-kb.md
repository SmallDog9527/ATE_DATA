---
name: programming-manual-kb
description: 编程手册知识库
whenToUse: "生成或修改STS8200/STS8300测试程序时，需要查阅板卡API、函数签名、编程范例。关键词：STS8200、STS8300、DVI400、FPVIe、板卡、API。  当需要生成或修改STS8200/STS8300测试程序（test.cpp）时，使用本知识库查找： - 板卡类名和函数签名（DVI400/FPVIe/CBIT128/CBITe等） - 程序框架回调函数（HardWareCfg/UserLoad等） - 全局函数（delay_ms/STSSetMultiSite等） - 两平台差异（板卡命名、工位绑定方式等） - 编程范例代码"
---

---
name: 编程手册知识库
trigger: 生成或修改STS8200/STS8300测试程序时，需要查阅板卡API、函数签名、编程范例
description: STS8200和STS8300编程手册蒸馏知识库，含API签名、板卡用法、差异对比、编程范例
关键词：STS8200、STS8300、DVI400、FPVIe、FOVIe、CBIT128、CBITe、ACSM、ACSe、HSD、DIO、DCM、QTMU、XTMU、AWG、板卡、API、编程手册、测试程序、HardWareCfg、VI源、继电器
---

# STS8200/STS8300 编程手册知识库

## 什么时候用

生成或修改STS8200/STS8300测试程序时，需要查阅板卡API、函数签名、编程范例。关键词：STS8200、STS8300、DVI400、FPVIe、板卡、API。

当需要生成或修改STS8200/STS8300测试程序（test.cpp）时，使用本知识库查找：
- 板卡类名和函数签名（DVI400/FPVIe/CBIT128/CBITe等）
- 程序框架回调函数（HardWareCfg/UserLoad等）
- 全局函数（delay_ms/STSSetMultiSite等）
- 两平台差异（板卡命名、工位绑定方式等）
- 编程范例代码

## 知识库文件位置

以下文件按平台分目录存放：

**STS8200**（`data/knowledge/STS8200/` 目录下）：

1. **STS8200_knowledge.md** — STS8200完整API参考（框架函数/全局函数/板卡类/算法库）
2. **STS8200_api.json** — STS8200全部281个函数的结构化数据
3. **programming_examples.md** — STS8200官方编程范例代码片段

**STS8300**（`data/knowledge/STS8300/` 目录下）：

4. **STS8300_knowledge.md** — STS8300完整API参考（e系列板卡/CBITe/ACSe等）
5. **STS8300_api.json** — STS8300全部274个函数的结构化数据
6. **programming_examples.md** — STS8300官方编程范例代码片段

## 关键决策规则

### 1. 判断平台
- 项目选择了STS8200 → 使用DVI400/PVI10A/OVI40/CBIT128/ACSM_PLUS/QTMU_PLUS/HSD/DIO_PLUS
- 项目选择了STS8300 → 使用FPVIe/FOVIe/HVIe/HPVIe/QVMe/FXVIe/CBITe/ACSe/QTMUe/DCM

### 2. 程序框架
两个平台都必须实现以下回调函数：
```
HardWareCfg() → InitBeforeTestFlow() → InitAfterTestFlow() → UserLoad() → UserInitAfterLoad()
→ 测试流程 → OnSot() → BinOutDut() → UserExit()
```

### 3. 工位绑定差异
- STS8200: `STSSetMultiSite(4)` + `STSCBIT128MultiSiteBind()`
- STS8300: `STSSetMultiSiteBind(4)` + `STSCBITeMultiSiteBind()` 或 `STSSetMultiSiteBindEx()`

### 4. VI源典型用法
```cpp
// STS8200
DVI400 dvi(0);
dvi.Set(voltage, current, range, clamp);
delay_ms(10);
dvi.MeasureVI(mode);
dvi.GetMeasResult(result);

// STS8300
FPVIe fpvi(0);
fpvi.Set(voltage, current, range, clamp);
delay_ms(10);
fpvi.MeasureVI(mode);
fpvi.GetMeasResult(result);
```

### 5. 查阅API
当需要某个函数的详细参数和用法时，读取对应平台的 api.json 文件（STS8200 → `data/knowledge/STS8200/STS8200_api.json`，STS8300 → `data/knowledge/STS8300/STS8300_api.json`），按函数名查找。
