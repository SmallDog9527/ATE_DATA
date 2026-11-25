// IP601
// TESTER: STS8200
// CONFIG: 4*FPVI10 + 6*FOVI + 1*DIO + 1*CBIT128 + 1*QTMU_PLUS
// IP601_XXX_A00_V01
// 1 Initial framework release

#include "STS8200.h"
#include "TREG.h"

//=============================================================================
// Global Defines
//=============================================================================
#define NUM_SITES   8
#define RELAY_DELAY 2

// Relay definitions (STS8200 multi-site offset = 32)
#define K1   1, 1+32, 1+64, 1+96
#define K2   2, 2+32, 2+64, 2+96
#define K3   3, 3+32, 3+64, 3+96
#define K4   4, 4+32, 4+64, 4+96
#define K5   5, 5+32, 5+64, 5+96
#define K8   8, 8+32, 8+64, 8+96
#define K11  11, 11+32, 11+64, 11+96
#define K13  13, 13+32, 13+64, 13+96

// Voltage versions
#define VIN_VER     5.0
#define VDD_VER     3.3
#define VEN_VER     1.8

//=============================================================================
// Global Board Instances
//=============================================================================
FOVI    VIN_FOVI0(0);       // VIN power supply
FOVI    EN_FOVI2(2);        // EN enable pin
FOVI    ILIM_FOVI3(3);      // ILIM current limit pin
FOVI    VDD_FOVI4(4);       // VDD logic supply
FOVI    AUX_FOVI5(5);       // AUX auxiliary pin
FOVI    SCL_FOVI6(6);       // I2C SCL (when used as VI)
FPVI10  OUT_FPVI0(0);       // Main output
FPVI10  OUT_FPVI1(1);       // Secondary output
FPVI10  FB_FPVI2(2);        // Feedback pin
FPVI10  SNS_FPVI3(3);       // Sense pin
DIO     dio(0);             // Digital I/O
CBIT128 cbit(0);            // Relay control
QTMU_PLUS qtmu0(0);         // Timing measurement

//=============================================================================
// TREG Trim Instance
//=============================================================================
TREG dut;

//=============================================================================
// HardWareCfg - Hardware Configuration
//=============================================================================
void HardWareCfg()
{
    STSEnableCfgCheck();
    STSSetMultiSite(NUM_SITES);

    // FOVI module binding (6 channels per site)
    StsSetModuleToSite(MD_FOVI, SITE_1, 0, 1, 2, 3, 4, 5, -1);
    StsSetModuleToSite(MD_FOVI, SITE_2, 6, 7, 8, 9, 10, 11, -1);
    StsSetModuleToSite(MD_FOVI, SITE_3, 12, 13, 14, 15, 16, 17, -1);
    StsSetModuleToSite(MD_FOVI, SITE_4, 18, 19, 20, 21, 22, 23, -1);

    // FPVI10 module binding (4 channels per site)
    StsSetModuleToSite(MD_FPVI10, SITE_1, 0, 1, 2, 3, -1);
    StsSetModuleToSite(MD_FPVI10, SITE_2, 4, 5, 6, 7, -1);
    StsSetModuleToSite(MD_FPVI10, SITE_3, 8, 9, 10, 11, -1);
    StsSetModuleToSite(MD_FPVI10, SITE_4, 12, 13, 14, 15, -1);

    // DIO module
    StsSetModuleToSite(MD_DIO, SITE_1, 0, -1);

    // CBIT128 relay control
    StsSetModuleToSite(MD_CBIT, SITE_1, 0, 1, 2, 3, -1);

    // QTMU_PLUS timing
    StsSetModuleToSite(MD_QTMUPLUS, SITE_1, 0, -1);
}

//=============================================================================
// InitBeforeTestFlow - Pre-test initialization
//=============================================================================
void InitBeforeTestFlow()
{
    // TODO: I2C setup
    // DIO_I2Cset(10e-6, 1.5, 0.0, 0.8, 0.3);

    // TODO: Load digital pattern
    // dio.LoadPatternWithLabel("00000000", "z1");

    // TODO: Initialize TREG
    // dut.init("IP601.treg", NUM_SITES, QC_FLAG, DO_TRIM);

    // TODO: Power up default state
    // VIN_FOVI0.Set(FV, 0, FOVI_20V, FOVI_10MA, RELAY_ON);
}

//=============================================================================
// InitAfterTestFlow - Post-test cleanup
//=============================================================================
void InitAfterTestFlow()
{
    // TODO: Disconnect all instruments
    // qtmu0.Disconnect();
    // dio.Disconnect();
    // cbit.SetOn(-1);

    // TODO: Power off all VI sources
    // VIN_FOVI0.Set(FV, 0, FOVI_20V, FOVI_100MA, RELAY_OFF);
    // EN_FOVI2.Set(FV, 0, FOVI_5V, FOVI_10MA, RELAY_OFF);
}

//=============================================================================
// SetupFailSite - Failed site setup
//=============================================================================
void SetupFailSite()
{
    // TODO: Safe state for failed sites
    // OUT_FPVI0.Set(FV, 0, FPVI10_20V, FPVI10_100MA, RELAY_ON);
}

//=============================================================================
// TEST_INFO - Part info, board ID, trim flag
//=============================================================================
DUT_API int TEST_INFO(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *Part_No = StsGetParam(funcindex, "PART_NO");
    // CParam *Board_ID = StsGetParam(funcindex, "BOARD_ID");
    // CParam *Rload = StsGetParam(funcindex, "RLOAD");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Read part number, board ID, trim flag
    // TODO: Set test conditions based on info

    return 0;
}

//=============================================================================
// TEST_OS - Open/Short test (all non-GND pins)
//=============================================================================
DUT_API int TEST_OS(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *OS_VIN = StsGetParam(funcindex, "OS_VIN");
    // CParam *OS_EN = StsGetParam(funcindex, "OS_EN");
    // CParam *OS_VDD = StsGetParam(funcindex, "OS_VDD");
    // CParam *OS_OUT = StsGetParam(funcindex, "OS_OUT");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Close relays for OS measurement
    // cbit.SetOn(K13, -1); delay_ms(RELAY_DELAY);

    // TODO: Force -100uA, clamp [-0.7V, 0.25V], measure voltage
    // VIN_FOVI0.Set(FI, -100e-6, FOVI_5V, FOVI_10MA, RELAY_ON); delay_ms(1);
    // VIN_FOVI0.MeasureVI(20, 10);
    // FOR_EACH_SITE(i, NUM_SITES) if (1) {
    //     double v = VIN_FOVI0.GetMeasResult(i, MVRET);
    //     StsSetTestResult(i, 0, v);
    // }

    // TODO: Power Off
    // VIN_FOVI0.Set(FI, 0, FOVI_5V, FOVI_10MA, RELAY_OFF);
    // cbit.SetOn(-1);

    return 0;
}

//=============================================================================
// TEST_P2P - Pin-to-Pin leakage test
//=============================================================================
DUT_API int TEST_P2P(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *P2P_LEAK_VIN = StsGetParam(funcindex, "P2P_LEAK_VIN");
    // CParam *P2P_LEAK_OUT = StsGetParam(funcindex, "P2P_LEAK_OUT");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Apply ~0.2V stress, measure leakage current
    // VIN_FOVI0.Set(FV, 0.2, FOVI_2V, FOVI_100UA, RELAY_ON); delay_ms(2);
    // VIN_FOVI0.MeasureVI(10, 10);
    // FOR_EACH_SITE(i, NUM_SITES) if (1) {
    //     double leak = VIN_FOVI0.GetMeasResult(i, MIRET);
    //     StsSetTestResult(i, 0, leak);
    // }

    // TODO: Power Off
    // VIN_FOVI0.Set(FV, 0, FOVI_2V, FOVI_100UA, RELAY_OFF);

    return 0;
}

//=============================================================================
// TEST_LKG_NORMAL - Normal voltage leakage (pre-AMR)
//=============================================================================
DUT_API int TEST_LKG_NORMAL(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *LKG_VIN = StsGetParam(funcindex, "LKG_VIN");
    // CParam *LKG_OUT = StsGetParam(funcindex, "LKG_OUT");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Apply normal operating voltage, measure leakage
    // VIN_FOVI0.Set(FV, VIN_VER, FOVI_20V, FOVI_1MA, RELAY_ON); delay_ms(2);
    // VIN_FOVI0.Set(FV, VIN_VER, FOVI_20V, FOVI_100UA, RELAY_ON); delay_ms(1);
    // VIN_FOVI0.MeasureVI(50, 10);
    // FOR_EACH_SITE(i, NUM_SITES) if (1) {
    //     double leak = VIN_FOVI0.GetMeasResult(i, MIRET);
    //     StsSetTestResult(i, 0, leak);
    // }

    // TODO: Power Off
    // VIN_FOVI0.Set(FV, 0, FOVI_20V, FOVI_100MA, RELAY_OFF);

    return 0;
}

//=============================================================================
// TEST_AMR - AMR voltage stress + leakage
//=============================================================================
DUT_API int TEST_AMR(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *AMR_LKG_VIN = StsGetParam(funcindex, "AMR_LKG_VIN");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Apply AMR stress voltage for 100ms
    // VIN_FOVI0.Set(FV, AMR_VIN, FOVI_20V, FOVI_1MA, RELAY_ON); delay_ms(100);
    // TODO: Measure leakage during/after stress
    // VIN_FOVI0.MeasureVI(50, 10);

    // TODO: Power Off
    // VIN_FOVI0.Set(FV, 0, FOVI_20V, FOVI_100MA, RELAY_OFF);

    return 0;
}

//=============================================================================
// TEST_POST_LKG1 - Post-AMR leakage + DELTA1
//=============================================================================
DUT_API int TEST_POST_LKG1(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *POST_LKG1_VIN = StsGetParam(funcindex, "POST_LKG1_VIN");
    // CParam *DELTA1_VIN = StsGetParam(funcindex, "DELTA1_VIN");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Measure leakage after AMR stress
    // TODO: Calculate DELTA1 = POST_LKG1 - LKG_NORMAL

    // TODO: Power Off

    return 0;
}

//=============================================================================
// TEST_OTP_PRE - Pre-trim OTP read (fresh flag, registers, leakage)
//=============================================================================
DUT_API int TEST_OTP_PRE(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *OTP_FRESH_FLAG = StsGetParam(funcindex, "OTP_FRESH_FLAG");
    // CParam *OTP_REG_READ = StsGetParam(funcindex, "OTP_REG_READ");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Read OTP fresh flag via I2C
    // TODO: Read trim registers
    // TODO: Measure pre-trim leakage

    // TODO: Power Off

    return 0;
}

//=============================================================================
// TEST_TRIM_PARAM - Trim loop (BGR_VREF -> BGR_IREF -> NVM -> LDO -> OSC -> RDAC)
//=============================================================================
DUT_API int TEST_TRIM_PARAM(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *BGR_VREF_PRE = StsGetParam(funcindex, "BGR_VREF_PRE");
    // CParam *BGR_VREF_POST = StsGetParam(funcindex, "BGR_VREF_POST");
    // CParam *BGR_VREF_TARGET = StsGetParam(funcindex, "BGR_VREF_TARGET");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Initialize TREG trim
    // dut.init("IP601.treg", NUM_SITES, QC_FLAG, DO_TRIM);

    // TODO: Trim loop - measure pre, trim, measure post
    // TRIM_NODE &trm_node = dut.trim("trm_vbg");
    // trm_node.pre(sts_result);
    // TODO: Apply trim code via I2C
    // trm_node.post(sts_result);
    // FOR_EACH_SITE(i, NUM_SITES) if (1) {
    //     BGR_VREF_PRE->SetTestResult(i, 0, sts_result[i]);
    // }

    // TODO: Power Off

    return 0;
}

//=============================================================================
// TEST_OTP_BURN - OTP burn trigger + status + readback
//=============================================================================
DUT_API int TEST_OTP_BURN(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *OTP_BURN_STATUS = StsGetParam(funcindex, "OTP_BURN_STATUS");
    // CParam *OTP_READBACK = StsGetParam(funcindex, "OTP_READBACK");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Trigger OTP burn via I2C
    // TODO: Read burn status
    // TODO: Readback trim values to verify

    // TODO: Power Off

    return 0;
}

//=============================================================================
// TEST_TRIM_POST_ALL - Post-burn trim re-measurement
//=============================================================================
DUT_API int TEST_TRIM_POST_ALL(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *BGR_VREF_POST_ALL = StsGetParam(funcindex, "BGR_VREF_POST_ALL");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Re-measure all trim parameters after OTP burn
    // TODO: Verify trim values are within spec

    // TODO: Power Off

    return 0;
}

//=============================================================================
// TEST_TRIM_VERIFY - Deep trim verification
//=============================================================================
DUT_API int TEST_TRIM_VERIFY(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *TRIM_VERIFY_BGR = StsGetParam(funcindex, "TRIM_VERIFY_BGR");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Deep verification of trim accuracy
    // TODO: Cross-check with datasheet limits

    // TODO: Power Off

    return 0;
}

//=============================================================================
// TEST_IQ - Quiescent current (Sleep/Standby/Active modes)
//=============================================================================
DUT_API int TEST_IQ(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *IQ_SLEEP = StsGetParam(funcindex, "IQ_SLEEP");
    // CParam *IQ_STANDBY = StsGetParam(funcindex, "IQ_STANDBY");
    // CParam *IQ_ACTIVE = StsGetParam(funcindex, "IQ_ACTIVE");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Sleep mode current
    // cbit.SetOn(K5, -1); delay_ms(RELAY_DELAY);
    // VIN_FOVI0.Set(FV, VIN_VER, FOVI_20V, FOVI_1MA, RELAY_ON); delay_ms(2);
    // EN_FOVI2.Set(FV, 0, FOVI_5V, FOVI_10MA, RELAY_OFF);
    // VIN_FOVI0.Set(FV, VIN_VER, FOVI_20V, FOVI_100UA, RELAY_ON); delay_ms(5);
    // VIN_FOVI0.MeasureVI(50, 10);
    // FOR_EACH_SITE(i, NUM_SITES) if (1) {
    //     double iq = VIN_FOVI0.GetMeasResult(i, MIRET);
    //     StsSetTestResult(i, 0, iq);
    // }

    // TODO: Standby mode current
    // TODO: Active mode current

    // TODO: Power Off
    // VIN_FOVI0.Set(FV, 0, FOVI_20V, FOVI_100MA, RELAY_OFF);
    // cbit.SetOn(-1);

    return 0;
}

//=============================================================================
// TEST_RDSON - Power driver on-resistance
//=============================================================================
DUT_API int TEST_RDSON(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *RDSON_5V = StsGetParam(funcindex, "RDSON_5V");
    // CParam *RDSON_3V3 = StsGetParam(funcindex, "RDSON_3V3");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Close relays for RDSON measurement
    // cbit.SetOn(K3, K11, K8, -1); delay_ms(RELAY_DELAY);

    // TODO: Power up VIN and EN
    // VIN_FOVI0.Set(FV, VIN_VER, FOVI_10V, FOVI_1MA, RELAY_ON, 1); delay_ms(1);
    // EN_FOVI2.Set(FV, VEN_VER, FOVI_2V, FOVI_10MA, RELAY_ON);

    // TODO: Force load current, measure voltage drop
    // OUT_FPVI0.Set(FI, -1.0, FPVI10_5V, FPVI10_1A, RELAY_ON, 0.5); delay_ms(2);
    // OUT_FPVI0.MeasureVI(50, 10);
    // FOR_EACH_SITE(i, NUM_SITES) if (1) {
    //     double vdrop = OUT_FPVI0.GetMeasResult(i, MVRET);
    //     double rdson = vdrop / 1.0;  // V/I = R
    //     StsSetTestResult(i, 0, rdson);
    // }

    // TODO: Power Off
    // OUT_FPVI0.Set(FI, 0, FPVI10_5V, FPVI10_1A, RELAY_OFF);
    // EN_FOVI2.Set(FV, 0, FOVI_5V, FOVI_10MA, RELAY_OFF);
    // VIN_FOVI0.Set(FV, 0, FOVI_10V, FOVI_100MA, RELAY_OFF);
    // cbit.SetOn(-1);

    return 0;
}

//=============================================================================
// TEST_VIH_VIL - Logic input threshold
//=============================================================================
DUT_API int TEST_VIH_VIL(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *VIH_EN = StsGetParam(funcindex, "VIH_EN");
    // CParam *VIL_EN = StsGetParam(funcindex, "VIL_EN");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Sweep EN pin voltage to find VIH/VIL thresholds
    // TODO: Monitor output state to detect transition

    // TODO: Power Off

    return 0;
}

//=============================================================================
// TEST_VOH_VOL - Logic output level
//=============================================================================
DUT_API int TEST_VOH_VOL(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *VOH = StsGetParam(funcindex, "VOH");
    // CParam *VOL = StsGetParam(funcindex, "VOL");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Set output high, measure VOH
    // TODO: Set output low, measure VOL

    // TODO: Power Off

    return 0;
}

//=============================================================================
// TEST_UVLO - Undervoltage lockout threshold + hysteresis
//=============================================================================
DUT_API int TEST_UVLO(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *UVLO_RISING = StsGetParam(funcindex, "UVLO_RISING");
    // CParam *UVLO_FALLING = StsGetParam(funcindex, "UVLO_FALLING");
    // CParam *UVLO_HYS = StsGetParam(funcindex, "UVLO_HYS");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Sweep VIN from low to high, find UVLO rising threshold
    // TODO: Sweep VIN from high to low, find UVLO falling threshold
    // TODO: Calculate hysteresis = UVLO_RISING - UVLO_FALLING

    // TODO: Power Off

    return 0;
}

//=============================================================================
// TEST_EC_FUNCTIONS - Maximum drive current + protection
//=============================================================================
DUT_API int TEST_EC_FUNCTIONS(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *ILIM_5V = StsGetParam(funcindex, "ILIM_5V");
    // CParam *OCP_LIMIT = StsGetParam(funcindex, "OCP_LIMIT");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Test maximum drive current capability
    // TODO: Test over-current protection (OCP) threshold

    // TODO: Power Off

    return 0;
}

//=============================================================================
// TEST_POST_LKG2 - Final leakage + DELTA2
//=============================================================================
DUT_API int TEST_POST_LKG2(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *POST_LKG2_VIN = StsGetParam(funcindex, "POST_LKG2_VIN");
    // CParam *DELTA2_VIN = StsGetParam(funcindex, "DELTA2_VIN");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Measure final leakage after all tests
    // TODO: Calculate DELTA2 = POST_LKG2 - LKG_NORMAL

    // TODO: Power Off

    return 0;
}

//=============================================================================
// TEST_POST_OS - Final safety Open/Short check
//=============================================================================
DUT_API int TEST_POST_OS(short funcindex, LPCTSTR funclabel)
{
    // {{AFX_STS_PARAM_PROTOTYPES
    // CParam *POST_OS_VIN = StsGetParam(funcindex, "POST_OS_VIN");
    // }}AFX_STS_PARAM_PROTOTYPES

    // TODO: Same as TEST_OS but as final safety check
    // TODO: Verify DUT survived all testing

    // TODO: Power Off
    // cbit.SetOn(-1);

    return 0;
}

//=============================================================================
// End of file
//=============================================================================
