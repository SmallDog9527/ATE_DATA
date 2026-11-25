---
name: os-leakage-test-writing
description: OS和漏电测试函数编写规范（基于Kefan/Judson标准+HL7548实战经验）
whenToUse: "编写或修改ATE测试程序中的Open/Short、P2P Leakage、Normal Leakage、AMR Stress、Post-Leakage、Delta Leakage测试函数时激活。关键词：OS、Open/Short、ILK、Leakage、P2P、AMR、漏电、漏电流、delta、应力"
---

# OS 和漏电测试函数编写规范

> 来源：Kefan/Judson 36个实际程序编码规范 + HL7548 实战经验教训
> 适用：STS8200 / STS8300，多站点并行测试

---

## 1. 测试类型总览（5种，不可混淆）

| 顺序 | 函数名 | 测试类型 | 电压 | 目的 | 限值量级 | 单位 |
|------|--------|---------|------|------|---------|------|
| 1 | ILK / P2P | P2P 漏电 | **0.3V 小电压** | pin间短路检测 | uA 级 | uA |
| 2 | ILK1 | 正常漏电（AMR前） | **5.0V 工作电压** | AMR前漏电基线 | uA 级 | uA |
| 3 | AMR | 绝对最大应力（工况） | **abs max 电压** | 极限电压应力，检测损坏 | mA 级 | mA |
| 4 | ILK2_DLK | AMR后漏电+差值 | **5.0V 工作电压** | AMR后复测 + delta | uA 级 | uA |
| 5 | ILK3 | 最终漏电 | **5.0V 工作电压** | 全部测试后最终漏电 | uA 级 | uA |

### ⚠️ 关键区分

**P2P vs 正常漏电**：
- P2P 用 **0.3V 小电压**（FOVI_2V 量程），只看有没有短路，芯片不启动
- 正常漏电用 **5.0V 工作电压**，看漏电流大小，芯片也不启动（只给一个pin加压，其余接0V）

**正常漏电 vs AMR**：
- 正常漏电：**5.0V 工作电压**，所有其他pin接0V，测**uA级漏电流**，用 FOVI_100UA 量程
- AMR：**abs max 电压**（6V/6.5V），特定工作条件（VIN供电+EN/FB条件+浮空），测**mA级应力电流**（检测短路/损坏），用 FOVI_10MA 或更大量程，持续100ms

### ⚠️ 漏电测试电压规则（重要）

**正常漏电测试用工作电压（5V），不是 abs max！**
**AMR 应力测试才用 abs max 电压（6V/6.5V）！**

- ILK1/ILK2_DLK/ILK3：用 **5.0V**（正常工作电压），FOVI_5V / FPVI10_5V 量程
- AMR：用 **abs max**（VIN/EN/FB/PG=6V, SW=6.5V），FOVI_10V / FPVI10_20V 量程

### ⚠️ 漏电测试电压规则（重要）

**漏电测试用绝对最大额定值（abs max），不是工作电压！**

从 Datasheet 第3节"绝对最大额定值"表查每个pin的最大电压：
- VIN/EN/FB/PG: abs max = 6V → 漏电测试加 6.0V
- SW: abs max = 6.5V → 漏电测试加 6.5V

不要用推荐工作电压（如 VIN=5V, VFB=0.45V），那是功能测试的条件。

---

## 2. OS (Open/Short) 测试写法

### 2.1 原理
灌 -1mA 电流，测引脚电压。正常二极管压降约 -0.3V ~ -0.6V。

### 2.2 标准模板

```cpp
DUT_API int OS(short funcindex, LPCTSTR funclabel)
{
    //{{AFX_STS_PARAM_PROTOTYPES
    CParam *OS_VIN = StsGetParam(funcindex, "OS_VIN");
    CParam *OS_EN  = StsGetParam(funcindex, "OS_EN");
    //}}AFX_STS_PARAM_PROTOTYPES

    double os_vin[4], os_en[4];

    cbit.SetOn(-1); delay_ms(2);

    // --- VIN via FPVI10 ---
    VIN_FPVI.Set(FV, 0, FPVI10_5V, FPVI10_100MA, RELAY_ON); delay_ms(5);
    VIN_FPVI.Set(FI, -1e-3, FPVI10_5V, FPVI10_100MA, RELAY_ON); delay_ms(1);
    VIN_FPVI.MeasureVI(20, 10);
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        os_vin[i] = VIN_FPVI.GetMeasResult(i, MVRET);
    }
    VIN_FPVI.Set(FI, 0, FPVI10_5V, FPVI10_100MA, RELAY_ON);
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        if (os_vin[i] > OS_VIN->judge_l && os_vin[i] < OS_VIN->judge_h)
            StsSetTestResult(i, 0, os_vin[i]);
        else StsSetTestResult(i, 0, -999.0);
    }

    // --- EN via FOVI ---
    EN_FOVI.Set(FV, 0, FOVI_5V, FOVI_10MA, RELAY_ON); delay_ms(5);
    EN_FOVI.Set(FI, -1e-3, FOVI_5V, FOVI_10MA, RELAY_ON); delay_ms(1);
    EN_FOVI.MeasureVI(20, 10);
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        os_en[i] = EN_FOVI.GetMeasResult(i, MVRET);
    }
    EN_FOVI.Set(FI, 0, FOVI_5V, FOVI_10MA, RELAY_ON);
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        if (os_en[i] > OS_EN->judge_l && os_en[i] < OS_EN->judge_h)
            StsSetTestResult(i, 0, os_en[i]);
        else StsSetTestResult(i, 0, -999.0);
    }

    cbit.SetOn(-1);
    return 0;
}
```

### 2.3 OS 写法规则（必须遵守）

1. **先 FV 0V 连继电器**：`Set(FV, 0, range, current_limit, RELAY_ON)` → delay 5ms
   - 不能直接 Set(FI)，否则继电器弹跳会导致测量错误
2. **再切 FI -1mA**：`Set(FI, -1e-3, range, current_limit, RELAY_ON)` → delay 1ms
3. **MeasureVI(20, 10)**：20个采样，10间隔
4. **GetMeasResult(site, MVRET)**：测电压用 MVRET
5. **复位**：`Set(FI, 0, range, current_limit, RELAY_ON)` — 电流归零
6. **Judge 判定**：用 `judge_l` / `judge_h`
   - pass → `StsSetTestResult(i, 0, value)`
   - fail → `StsSetTestResult(i, 0, -999.0)`
7. **继电器**：开头 `cbit.SetOn(-1)` + 结尾 `cbit.SetOn(-1)`

### 2.4 ⚠️ OS 量程选择（最容易出错）

**FI 模式下 Set 参数**：`Set(FI, current, voltage_range, current_range, relay)`

| 通道类型 | 电压量程 | 电流量程 | 说明 |
|---------|---------|---------|------|
| FPVI10 (VIN/SW) | FPVI10_5V | FPVI10_100MA | -1mA < 100mA ✅ |
| FOVI (EN) | FOVI_5V | **FOVI_10MA** | -1mA < 10mA ✅ |
| FOVI (PG/FB) | FOVI_5V | **FOVI_10MA** | -1mA < 10mA ✅ |

**❌ 常见错误**：PG/FB 用 FOVI_100UA 灌 -1mA → **超出量程！**
- FOVI_100UA = 100uA = 0.1mA，而 -1mA = 1000uA，远超量程
- 灌 -1mA 的引脚，电流量程至少用 **FOVI_1MA**，推荐 **FOVI_10MA**（留余量）

---

## 3. P2P Leakage 测试写法

### 3.1 原理
每个 pin 加 0.3V 小电压，其余 0V，测漏电流。检测 pin 间短路。

### 3.2 标准模板

```cpp
DUT_API int ILK(short funcindex, LPCTSTR funclabel)
{
    //{{AFX_STS_PARAM_PROTOTYPES
    CParam *ILK_VIN = StsGetParam(funcindex, "ILK_VIN");
    //}}AFX_STS_PARAM_PROTOTYPES

    double ilk_vin[4];

    cbit.SetOn(-1); delay_ms(2);

    // --- VIN P2P: force 0.3V, others 0V ---
    VIN_FPVI.Set(FV, 0.3, FPVI10_5V, FPVI10_1MA, RELAY_ON);
    VIN_FPVI.Set(FV, 0.3, FPVI10_5V, FPVI10_100UA, RELAY_ON); delay_ms(2);
    // others at 0V
    EN_FOVI.Set(FV, 0, FOVI_2V, FOVI_100UA, RELAY_ON);
    PG_FOVI.Set(FV, 0, FOVI_2V, FOVI_100UA, RELAY_ON);
    FB_FOVI.Set(FV, 0, FOVI_2V, FOVI_100UA, RELAY_ON);
    SW_FPVI.Set(FV, 0, FPVI10_5V, FPVI10_100UA, RELAY_ON);
    VIN_FPVI.MeasureVI(10, 10);
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        ilk_vin[i] = VIN_FPVI.GetMeasResult(i, MIRET) * 1e6;  // A -> uA
        StsSetTestResult(i, 0, ilk_vin[i]);
    }

    cbit.SetOn(-1);
    return 0;
}
```

### 3.3 P2P 写法规则

1. **电压**：所有 pin 一律 **0.3V**（小电压，不启动芯片）
2. **量程**：FOVI 通道用 **FOVI_2V**，FPVI10 通道用 **FPVI10_5V**
3. **两步 Set 法**：先 `FOVI_1MA` 量程，再 `FOVI_100UA` 量程（提高精度）
4. **其余 pin 设 0V**：被测 pin 加 0.3V，其他 pin 全部设 0V
5. **MeasureVI(10, 10)**
6. **GetMeasResult(site, MIRET)**：测电流用 MIRET
7. **单位转换**：`* 1e6`（MIRET 返回安培，乘1e6转uA）
8. **直接 StsSetTestResult**：无 judge，PGS 自动判限值

---

## 4. Normal Leakage (ILK1/ILK2/ILK3) 测试写法

### 4.1 原理
每个 pin 加 **5.0V 工作电压**，其余 0V，测漏电流。AMR前/AMR后/最终各测一次。

### 4.2 标准模板

```cpp
DUT_API int ILK1(short funcindex, LPCTSTR funclabel)
{
    //{{AFX_STS_PARAM_PROTOTYPES
    CParam *ILK1_VIN = StsGetParam(funcindex, "ILK1_VIN");
    //}}AFX_STS_PARAM_PROTOTYPES

    double ilk1_vin[4];

    cbit.SetOn(-1); delay_ms(2);

    // --- VIN leakage: force 5.0V (operating), others 0V ---
    VIN_FPVI.Set(FV, 5.0, FPVI10_5V, FPVI10_100UA, RELAY_ON);
    EN_FOVI.Set(FV, 0, FOVI_5V, FOVI_100UA, RELAY_ON);
    PG_FOVI.Set(FV, 0, FOVI_5V, FOVI_100UA, RELAY_ON);
    FB_FOVI.Set(FV, 0, FOVI_5V, FOVI_100UA, RELAY_ON);
    SW_FPVI.Set(FV, 0, FPVI10_5V, FPVI10_100UA, RELAY_ON); delay_ms(2);
    VIN_FPVI.MeasureVI(10, 10);
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        ilk1_vin[i] = VIN_FPVI.GetMeasResult(i, MIRET) * 1e6;
        StsSetTestResult(i, 0, ilk1_vin[i]);
    }

    cbit.SetOn(-1);
    return 0;
}
```

### 4.2 Normal Leakage 写法规则

1. **电压**：**5.0V 工作电压**（不是 abs max！abs max 只用于 AMR 应力测试）
2. **量程**：5V 用 FOVI_5V / FPVI10_5V 即可
3. **电流量程**：FOVI_100UA（测uA级漏电，需要高精度）
4. **其余 pin 设 0V**：被测 pin 加 5.0V，其他 pin 设 0V
5. **MeasureVI(10, 10)**
6. **GetMeasResult(site, MIRET) * 1e6**：转 uA
7. **直接 StsSetTestResult**：无 judge
8. **ILK2_DLK 额外**：测完 ILK2 后计算 delta = ILK2 - ILK1

### 4.3 Delta Leakage (ILK2_DLK)

```cpp
// In ILK2_DLK function, after measuring ILK2 values:
FOR_EACH_SITE(i, NUM_SITES) if (1) {
    dilk_vin[i] = ilk2_vin[i] - ilk1_vin[i];
    StsSetTestResult(i, 0, dilk_vin[i]);
}
```
- delta 限值通常 ±0.5uA（看 TestPlan）
- ILK1 的值需要在 ILK2_DLK 中可获取（用全局变量或在同一函数中重测）

---

## 5. AMR Stress 测试写法

### 5.1 原理
对每个 pin 在**特定工作条件**下加 abs max 电压应力，持续100ms，测应力电流（mA级）。
检测芯片在极限电压下是否损坏（短路=大电流）。

### ⚠️ 5.2 AMR 两种写法（重要区分）

#### 5.2.1 隔离应力写法（旧式，简单）
所有其他 pin 接 0V/GND，芯片不上电。逐个 pin 加 abs max 电压。
- 优点：简单，干扰小
- 缺点：不符合芯片实际工作条件

#### 5.2.2 工况应力写法（研发标准，推荐）✅
VIN 给 abs max 电压作为电源，芯片处于特定工作状态，再对被测 pin 加 abs max 应力。
- 每个被测 pin 的工作条件**不同**，必须按研发方案执行
- 更贴近实际使用场景，能发现工况下的损坏

### 5.3 工况应力写法模板（研发标准）

```cpp
DUT_API int AMR(short funcindex, LPCTSTR funclabel)
{
    //{{AFX_STS_PARAM_PROTOTYPES
    CParam *AMR_VIN = StsGetParam(funcindex, "AMR_VIN");
    CParam *AMR_EN  = StsGetParam(funcindex, "AMR_EN");
    CParam *AMR_SW  = StsGetParam(funcindex, "AMR_SW");
    CParam *AMR_FB  = StsGetParam(funcindex, "AMR_FB");
    CParam *AMR_PG  = StsGetParam(funcindex, "AMR_PG");
    //}}AFX_STS_PARAM_PROTOTYPES

    double amr_vin[4], amr_en[4], amr_sw[4], amr_fb[4], amr_pg[4];

    // Relay: K_VIN_CDEC ON (VIN decoupling), others OFF for direct pin access
    cbit.SetOn(-1); delay_ms(2);
    cbit.SetOn(K_VIN_CDEC, -1); delay_ms(2);

    // === 1. VIN stress: VIN=6.0V, all others at 0V (isolation) ===
    EN_FOVI.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    PG_FOVI.Set(FV, 0, FOVI_10V, FOVI_100UA, RELAY_ON);
    FB_FOVI.Set(FV, 0, FOVI_10V, FOVI_100UA, RELAY_ON);
    SW_FPVI.Set(FV, 0, FPVI10_20V, FPVI10_100MA, RELAY_ON);
    VIN_FPVI.Set(FV, 6.0, FPVI10_20V, FPVI10_1A, RELAY_ON, 1.0);
    delay_ms(90);
    VIN_FPVI.MeasureVI(10, 10);
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        amr_vin[i] = VIN_FPVI.GetMeasResult(i, MIRET) * 1e3;  // A -> mA
    }
    delay_ms(10);
    // Reset all pins to 0V, disconnect non-VIN
    VIN_FPVI.Set(FV, 0, FPVI10_20V, FPVI10_1A, RELAY_ON); delay_ms(2);
    EN_FOVI.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    // ... disconnect all ...

    // === 2. SW stress: VIN=6.0V power, EN=0, FB/PG float, SW=6.5V ===
    EN_FOVI.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);  // EN=0 (chip disabled)
    // FB, PG float: relays OFF (not connected)
    VIN_FPVI.Set(FV, 6.0, FPVI10_20V, FPVI10_1A, RELAY_ON); delay_ms(5);
    SW_FPVI.Set(FV, 6.5, FPVI10_20V, FPVI10_100MA, RELAY_ON, 1.0);
    delay_ms(90);
    SW_FPVI.MeasureVI(10, 10);
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        amr_sw[i] = SW_FPVI.GetMeasResult(i, MIRET) * 1e3;
    }
    // Reset: SW to 0, VIN to 0, disconnect EN

    // === 3. FB stress: VIN=6.0V power, EN=6.0V(=VIN), PG float, FB=6.0V ===
    EN_FOVI.Set(FV, 6.0, FOVI_10V, FOVI_10MA, RELAY_ON);  // EN=VIN (chip enabled)
    // PG float: relay OFF
    VIN_FPVI.Set(FV, 6.0, FPVI10_20V, FPVI10_1A, RELAY_ON); delay_ms(5);
    FB_FOVI.Set(FV, 6.0, FOVI_10V, FOVI_100UA, RELAY_ON, 1.0);
    delay_ms(90);
    FB_FOVI.MeasureVI(10, 10);
    // ... reset ...

    // === 4. PG stress: VIN=6.0V, EN=6.0V(=VIN), FB=0.45V, PG=6.0V ===
    EN_FOVI.Set(FV, 6.0, FOVI_10V, FOVI_10MA, RELAY_ON);  // EN=VIN
    FB_FOVI.Set(FV, 0.45, FOVI_5V, FOVI_100UA, RELAY_ON); // FB=0.45V (normal ref)
    VIN_FPVI.Set(FV, 6.0, FPVI10_20V, FPVI10_1A, RELAY_ON); delay_ms(5);
    PG_FOVI.Set(FV, 6.0, FOVI_10V, FOVI_100UA, RELAY_ON, 1.0);
    delay_ms(90);
    PG_FOVI.MeasureVI(10, 10);
    // ... reset ...

    // === 5. EN stress: VIN=6.0V power, FB/PG float, EN=6.0V ===
    // FB, PG float: relays OFF
    VIN_FPVI.Set(FV, 6.0, FPVI10_20V, FPVI10_1A, RELAY_ON); delay_ms(5);
    EN_FOVI.Set(FV, 6.0, FOVI_10V, FOVI_10MA, RELAY_ON, 1.0);
    delay_ms(90);
    EN_FOVI.MeasureVI(10, 10);
    // ... reset ...

    PowerOffAll();

    // Datalog
    FOR_EACH_SITE(i, NUM_SITES) if (1) {
        AMR_VIN->SetTestResult(i, 0, amr_vin[i]);
        AMR_EN->SetTestResult(i, 0, amr_en[i]);
        AMR_SW->SetTestResult(i, 0, amr_sw[i]);
        AMR_FB->SetTestResult(i, 0, amr_fb[i]);
        AMR_PG->SetTestResult(i, 0, amr_pg[i]);
    }
    return 0;
}
```

### 5.4 AMR 工况应力条件表（HL7548 研发方案）

| 被测引脚 | VIN | EN | FB | PG | 被测引脚电压 | 说明 |
|---------|-----|-----|-----|-----|------------|------|
| VIN | **6.0V应力** | 0V | 0V | 0V | — | 隔离应力（全GND） |
| SW | 6.0V电源 | 0V | 浮空 | 浮空 | **6.5V应力** | 芯片disabled |
| FB | 6.0V电源 | 6.0V(=VIN) | **6.0V应力** | 浮空 | — | 芯片enabled |
| PG | 6.0V电源 | 6.0V(=VIN) | 0.45V | **6.0V应力** | — | 芯片enabled+FB参考 |
| EN | 6.0V电源 | **6.0V应力** | 浮空 | 浮空 | — | VIN供电 |

### ⚠️ 5.5 AMR 工况应力写法规则（必须遵守）

1. **每个 pin 的工作条件不同**：不能统一设"所有其他 pin = 0V"
2. **浮空 = relay OFF**：该 pin 不连接仪器，自然浮空（不是设0V！）
3. **EN=VIN**：EN 引脚设为与 VIN 相同电压（芯片使能），不是简单0V
4. **FB=0.45V**：PG 测试时 FB 要接正常参考电压（FOVI_5V 量程足够）
5. **VIN 先上电**：VIN 电源稳定后再加被测 pin 应力（delay_ms(5)）
6. **电压**：abs max（同漏电测试），量程用 FPVI10_20V / FOVI_10V
7. **电流量程**：被测 pin 用大量程（FPVI10_100MA / FOVI_10MA），VIN 供电用 FPVI10_1A
8. **应力时间**：delay_ms(90) + MeasureVI(10,10) ≈ 100ms
9. **slew rate**：被测应力 pin 加 `, 1.0` 参数控制斜率，VIN 电源不加
10. **单位转换**：`* 1e3`（A → mA）
11. **每个 pin 测完必须断电复位**：被测 pin → 0V → VIN → 0V → 断开继电器
12. **继电器**：K_VIN_CDEC ON（VIN去耦电容），其余 OFF 实现直连

### ⚠️ 5.6 浮空 vs 接地（最容易混淆）

| 研发说"浮空" | 研发说"正常接" | 研发说"接0.45V" |
|-------------|--------------|----------------|
| relay OFF（不连接仪器） | relay ON + 设指定电压 | relay ON + FV 0.45V |
| ❌ 不能设 FV 0V 连继电器 | 不是浮空！ | FOVI_5V 量程 |

**关键**：浮空 ≠ 接0V。浮空是断开继电器，让 pin 完全不连仪器。

---

## 6. 量程速查表

### FOVI 量程

| 量程常量 | 电压范围 | 电流范围 | 用途 |
|---------|---------|---------|------|
| FOVI_2V | ≤ 2V | — | P2P (0.3V) |
| FOVI_5V | ≤ 5V | — | OS (FI模式钳位) |
| FOVI_10V | ≤ 10V | — | 漏电 (6V abs max) |
| FOVI_20V | ≤ 20V | — | 大电压测试 |
| FOVI_100UA | — | ≤ 100uA | 漏电测量（高精度） |
| FOVI_1MA | — | ≤ 1mA | P2P 第一步 / OS 小电流 |
| FOVI_10MA | — | ≤ 10mA | OS (-1mA) / AMR 应力 |
| FOVI_100MA | — | ≤ 100mA | 大电流测试 |

### FPVI10 量程

| 量程常量 | 电压范围 | 电流范围 | 用途 |
|---------|---------|---------|------|
| FPVI10_5V | ≤ 5V | — | OS / P2P |
| FPVI10_20V | ≤ 20V | — | 漏电(6V) / AMR(6.5V) / VIN供电 |
| FPVI10_100UA | — | ≤ 100uA | 漏电测量 |
| FPVI10_1MA | — | ≤ 1mA | P2P 第一步 |
| FPVI10_100MA | — | ≤ 100mA | OS (-1mA) |
| FPVI10_1A | — | ≤ 1A | AMR 应力 / VIN 供电 |

### ⚠️ 不存在的量程
- FPVI10_5A **不存在**
- FPVI10_10V **不存在**
- FPVI10_2V **不存在**（FPVI10 最小电压量程是 5V）

---

## 7. 常见错误清单

| # | 错误 | 后果 | 正确做法 |
|---|------|------|---------|
| 1 | OS 中 PG/FB 用 FOVI_100UA 灌 -1mA | 超出量程，测量错误或报错 | 用 FOVI_10MA |
| 2 | OS 直接 Set(FI) 不先 Set(FV,0) | 继电器弹跳导致测量不稳 | 先 FV 0V delay 5ms，再切 FI |
| 3 | OS 用 SetTestResult 不判断 pass/fail | fail 的也写入 datalog | 用 StsSetTestResult + judge_l/judge_h，fail 写 -999 |
| 4 | P2P 用 5V 正常电压 | 跟正常漏电重复，失去短路检测意义 | P2P 用 0.3V |
| 5 | 正常漏电用 abs max 电压(6V/6.5V) | 漏电测试应用工作电压，abs max 只用于 AMR 应力 | 用 5.0V 工作电压，FOVI_5V/FPVI10_5V 量程 |
| 6 | 正常漏电 FB 用 FOVI_2V 加 5V | 超出量程（FOVI_2V 只到2V） | 5V 用 FOVI_5V 量程 |
| 7 | AMR 测 uA 级精度 | 应力电流是 mA 级，量程太小测不准 | AMR 用 FOVI_10MA / FPVI10_100MA |
| 8 | AMR 所有 pin 统一设 0V（隔离式） | 不符合研发工况应力方案 | 按研发方案：VIN供电+EN/FB特定条件+浮空 |
| 9 | AMR 把"浮空"写成 FV 0V 连继电器 | 不是浮空，是接地！浮空 = relay OFF | 浮空 = relay OFF（不连仪器） |
| 10 | AMR 测 SW 时 EN=VIN（使能芯片） | 芯片启动，SW有开关动作干扰测量 | 测 SW 时 EN=0（芯片disabled） |
| 11 | AMR 测 FB/PG 时 EN=0（禁用芯片） | 芯片不工作，FB/PG状态不对 | 测 FB/PG 时 EN=VIN（芯片enabled） |
| 12 | AMR 测 PG 时 FB 浮空 | 芯片没有参考电压，PG状态不确定 | 测 PG 时 FB=0.45V（正常参考电压） |
| 13 | ILK 和 ILK1 用相同电压 | 两个函数重复 | ILK=0.3V(P2P)，ILK1=6V(abs max) |
| 14 | 漏电结果不转单位 | MIRET 返回安培，数值极小 | P2P/漏电 `*1e6`转uA，AMR `*1e3`转mA |
| 15 | AMR 不保留 VIN 应力测试 | 遗漏 VIN pin 的 abs max 应力 | 保留 VIN=6V 隔离应力（全GND），再测 SW/FB/PG/EN 工况应力 |

---

## 8. 函数命名约定

| 函数名 | 含义 | 在测试流程中的位置 |
|--------|------|------------------|
| OS | Open/Short (Pre) | AMR 前 |
| ILK | P2P Leakage (短路检测) | AMR 前，OS 之后 |
| ILK1 | Normal Leakage (AMR前基线) | AMR 前，ILK 之后 |
| AMR | Absolute Maximum Rating Stress | ILK1 之后 |
| ILK2_DLK | Post-AMR Leakage + Delta | AMR 之后 |
| ILK3 | Final Leakage (最终漏电) | 所有功能测试之后 |
| OS_POST | Open/Short (Post) | 最终，OTP 之前 |

### 标准测试流程顺序
```
OS → ILK(P2P) → ILK1(正常漏电) → AMR(应力) → ILK2_DLK(AMR后漏电+delta)
→ [Trim] → [功能测试] → ILK3(最终漏电) → OS_POST(最终OS)
```
