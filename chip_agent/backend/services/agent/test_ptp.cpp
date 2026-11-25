#include "stdafx.h"
#include "math.h"
#include "Config.h"

// IP601
// TESTER:STS8200
// CONFIG:4*FPVI10+8*FOVI+1*DIO+1*CBIT128+1*QTMU_PLUS
// PTP_TEST_PROGRAM V01
// 1 Pin-to-Pin leakage test for all 16 pins
// 2 Method: Force 0.3V on each pin, measure leakage current (uA)

//=========================================================================
// HardWareCfg - Hardware configuration for 4 sites
//=========================================================================
DUT_API void HardWareCfg()
{
    StsSetModuleToSite(MD_FPVI10, SITE_1, 0, 1, -1);
    StsSetModuleToSite(MD_FPVI10, SITE_2, 2, 3, -1);
    StsSetModuleToSite(MD_FPVI10, SITE_3, 4, 5, -1);
    StsSetModuleToSite(MD_FPVI10, SITE_4, 6, 7, -1);

    StsSetModuleToSite(MD_FOVI, SITE_1, 0, 1, 2, 3, 4, 5, 6, 7, 32, 33, 34, 35, -1);
    StsSetModuleToSite(MD_FOVI, SITE_2, 8, 9, 10, 11, 12, 13, 14, 15, 36, 37, 38, 39, -1);
    StsSetModuleToSite(MD_FOVI, SITE_3, 16, 17, 18, 19, 20, 21, 22, 23, 40, 41, 42, 43, -1);
    StsSetModuleToSite(MD_FOVI, SITE_4, 24, 25, 26, 27, 28, 29, 30, 31, 44, 45, 46, 47, -1);

    StsSetModuleToSite(MD_QTMUPLUS, SITE_1, 0, -1);
    StsSetModuleToSite(MD_QTMUPLUS, SITE_2, 1, -1);
    StsSetModuleToSite(MD_QTMUPLUS, SITE_3, 2, -1);
    StsSetModuleToSite(MD_QTMUPLUS, SITE_4, 3, -1);
}

//=========================================================================
// InitBeforeTestFlow - Power down all pins before test
//=========================================================================
DUT_API void InitBeforeTestFlow()
{
    FO_HSG.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SENP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SW.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SENN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_FB.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SUP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_LSG.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_BST.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_ITH.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_EN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_FREQ.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SYNC_SPS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_MODE.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_VCC.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FP_BST_SW.Set(FV, 0, FPVI10_10V, FPVI10_10MA, RELAY_ON);
    FP_BIAS.Set(FV, 0, FPVI10_10V, FPVI10_10MA, RELAY_ON);
    delay_ms(5);

    FO_HSG.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SENP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SW.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SENN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_FB.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SUP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_LSG.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_BST.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_ITH.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_EN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_FREQ.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SYNC_SPS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_MODE.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_VCC.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FP_BST_SW.Set(FV, 0, FPVI10_10V, FPVI10_10MA, RELAY_OFF);
    FP_BIAS.Set(FV, 0, FPVI10_10V, FPVI10_10MA, RELAY_OFF);
    delay_ms(1);
    Cbit.SetOn(-1);
    Dio.Disconnect();
}

//=========================================================================
// InitAfterTestFlow - Clean up after all tests
//=========================================================================
DUT_API void InitAfterTestFlow()
{
    FO_HSG.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SENP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SW.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SENN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_FB.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SUP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_LSG.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_BST.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_ITH.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_EN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_FREQ.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SYNC_SPS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_MODE.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_VCC.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FP_BST_SW.Set(FV, 0, FPVI10_10V, FPVI10_10MA, RELAY_ON);
    FP_BIAS.Set(FV, 0, FPVI10_10V, FPVI10_10MA, RELAY_ON);
    delay_ms(5);

    FO_HSG.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SENP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SW.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SENN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_FB.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SUP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_LSG.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_BST.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_ITH.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_EN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_FREQ.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SYNC_SPS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_MODE.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_VCC.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FP_BST_SW.Set(FV, 0, FPVI10_10V, FPVI10_10MA, RELAY_OFF);
    FP_BIAS.Set(FV, 0, FPVI10_10V, FPVI10_10MA, RELAY_OFF);
    delay_ms(1);
    Cbit.SetOn(-1);
    Dio.Disconnect();
}

//=========================================================================
// SetupFailSite - Safe state for failed sites
//=========================================================================
DUT_API void SetupFailSite(const unsigned char* byFailSite)
{
    FO_HSG.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SENP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SW.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SENN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_FB.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SUP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_LSG.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_BST.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_ITH.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_EN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_FREQ.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SYNC_SPS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_MODE.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_VCC.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FP_BST_SW.Set(FV, 0, FPVI10_10V, FPVI10_10MA, RELAY_ON);
    FP_BIAS.Set(FV, 0, FPVI10_10V, FPVI10_10MA, RELAY_ON);
    delay_ms(10);

    FO_HSG.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SENP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SW.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SENN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_FB.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SUP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_LSG.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_BST.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_ITH.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_EN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_FREQ.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SYNC_SPS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_MODE.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_VCC.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FP_BST_SW.Set(FV, 0, FPVI10_10V, FPVI10_10MA, RELAY_OFF);
    FP_BIAS.Set(FV, 0, FPVI10_10V, FPVI10_10MA, RELAY_OFF);
    delay_ms(10);
    Cbit.SetOn(-1);
}


//=========================================================================
// PTP_LEAKAGE_TEST - Pin-to-Pin leakage test for all 16 pins
// Method: Force 0.3V on each pin (low current range), measure leakage
// Pass: |I_leak| < limit (typically < 1uA for logic pins)
// Note: All other pins are grounded (0V) to detect pin-to-pin shorts
//=========================================================================
DUT_API int PTP_LEAKAGE_TEST(short funcindex, LPCTSTR funclabel)
{
    //{{AFX_STS_PARAM_PROTOTYPES
    CParam *TP2P_HSG = StsGetParam(funcindex, "TP2P_HSG");
    CParam *TP2P_SW = StsGetParam(funcindex, "TP2P_SW");
    CParam *TP2P_SS = StsGetParam(funcindex, "TP2P_SS");
    CParam *TP2P_SENN = StsGetParam(funcindex, "TP2P_SENN");
    CParam *TP2P_SENP = StsGetParam(funcindex, "TP2P_SENP");
    CParam *TP2P_FB = StsGetParam(funcindex, "TP2P_FB");
    CParam *TP2P_ITH = StsGetParam(funcindex, "TP2P_ITH");
    CParam *TP2P_EN = StsGetParam(funcindex, "TP2P_EN");
    CParam *TP2P_BST = StsGetParam(funcindex, "TP2P_BST");
    CParam *TP2P_LSG = StsGetParam(funcindex, "TP2P_LSG");
    CParam *TP2P_SUP = StsGetParam(funcindex, "TP2P_SUP");
    CParam *TP2P_BIAS = StsGetParam(funcindex, "TP2P_BIAS");
    CParam *TP2P_VCC = StsGetParam(funcindex, "TP2P_VCC");
    CParam *TP2P_MODE = StsGetParam(funcindex, "TP2P_MODE");
    CParam *TP2P_SYNC_SPS = StsGetParam(funcindex, "TP2P_SYNC_SPS");
    CParam *TP2P_FREQ = StsGetParam(funcindex, "TP2P_FREQ");
    //}}AFX_STS_PARAM_PROTOTYPES

    double leak_hsg[NUM_SITES] = {0};
    double leak_sw[NUM_SITES] = {0};
    double leak_ss[NUM_SITES] = {0};
    double leak_senn[NUM_SITES] = {0};
    double leak_senp[NUM_SITES] = {0};
    double leak_fb[NUM_SITES] = {0};
    double leak_ith[NUM_SITES] = {0};
    double leak_en[NUM_SITES] = {0};
    double leak_bst[NUM_SITES] = {0};
    double leak_lsg[NUM_SITES] = {0};
    double leak_sup[NUM_SITES] = {0};
    double leak_bias[NUM_SITES] = {0};
    double leak_vcc[NUM_SITES] = {0};
    double leak_mode[NUM_SITES] = {0};
    double leak_sync[NUM_SITES] = {0};
    double leak_freq[NUM_SITES] = {0};

    // Step 1: Close relays for first group
    Cbit.SetOn(K1_FOxHSG, K2_FOxSW_FP0LxSW, K3_F0xSS, K8_FOxITH, K12_F0xBST,
               K13_FOxLSG, K14_FPxBIAS, K20_FOxMODE, K23_FOxSYNC_SPS, -1);
    delay_ms(2);

    // --- TP2P_SW ---
    FO_SW.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_SW.Set(FV, 0.3, FOVI_1V, FOVI_10UA, RELAY_ON);
    delay_ms(1);
    FO_SW.MeasureVI(2000, 15);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_sw[i] = FO_SW.GetMeasResult(i, MIRET);
        TP2P_SW->SetTestResult(i, 0, leak_sw[i] * 1E6);
    }
    FO_SW.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_SW.Set(FV, 0.0, FOVI_1V, FOVI_1MA, RELAY_ON);

    // --- TP2P_HSG ---
    FO_HSG.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_HSG.Set(FV, 0.3, FOVI_1V, FOVI_10UA, RELAY_ON);
    delay_ms(3);
    FO_HSG.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_hsg[i] = FO_HSG.GetMeasResult(i, MIRET);
        TP2P_HSG->SetTestResult(i, 0, leak_hsg[i] * 1E6);
    }
    FO_HSG.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_HSG.Set(FV, 0, FOVI_1V, FOVI_1MA, RELAY_ON);

    // --- TP2P_SS ---
    FO_SS.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_SS.Set(FV, 0.3, FOVI_1V, FOVI_10UA, RELAY_ON);
    delay_ms(2);
    FO_SS.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_ss[i] = FO_SS.GetMeasResult(i, MIRET);
        TP2P_SS->SetTestResult(i, 0, leak_ss[i] * 1E6);
    }
    FO_SS.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_SS.Set(FV, 0, FOVI_1V, FOVI_1MA, RELAY_ON);

    // --- TP2P_ITH ---
    FO_ITH.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_ITH.Set(FV, 0.3, FOVI_1V, FOVI_10UA, RELAY_ON);
    delay_ms(1);
    FO_ITH.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_ith[i] = FO_ITH.GetMeasResult(i, MIRET);
        TP2P_ITH->SetTestResult(i, 0, leak_ith[i] * 1E6);
    }
    FO_ITH.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_ITH.Set(FV, 0, FOVI_1V, FOVI_1MA, RELAY_ON);

    // --- TP2P_EN ---
    FO_EN.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_EN.Set(FV, 0.2, FOVI_1V, FOVI_10UA, RELAY_ON);
    delay_ms(3);
    FO_EN.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_en[i] = FO_EN.GetMeasResult(i, MIRET);
        TP2P_EN->SetTestResult(i, 0, leak_en[i] * 1E6);
    }
    FO_EN.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_EN.Set(FV, 0, FOVI_1V, FOVI_1MA, RELAY_ON);

    // --- TP2P_BST ---
    FO_BST.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_BST.Set(FV, 0.3, FOVI_1V, FOVI_10UA, RELAY_ON);
    delay_ms(1);
    FO_BST.MeasureVI(50, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_bst[i] = FO_BST.GetMeasResult(i, MIRET);
        TP2P_BST->SetTestResult(i, 0, leak_bst[i] * 1E6);
    }
    FO_BST.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_BST.Set(FV, 0, FOVI_1V, FOVI_1MA, RELAY_ON);

    // --- TP2P_LSG ---
    FO_LSG.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_LSG.Set(FV, 0.3, FOVI_1V, FOVI_10UA, RELAY_ON);
    delay_ms(1);
    FO_LSG.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_lsg[i] = FO_LSG.GetMeasResult(i, MIRET);
        TP2P_LSG->SetTestResult(i, 0, leak_lsg[i] * 1E6);
    }
    FO_LSG.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_LSG.Set(FV, 0, FOVI_1V, FOVI_1MA, RELAY_ON);

    // --- TP2P_SUP ---
    FO_SUP.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_SUP.Set(FV, 0.3, FOVI_1V, FOVI_10UA, RELAY_ON);
    delay_ms(1);
    FO_SUP.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_sup[i] = FO_SUP.GetMeasResult(i, MIRET);
        TP2P_SUP->SetTestResult(i, 0, leak_sup[i] * 1E6);
    }
    FO_SUP.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_SUP.Set(FV, 0, FOVI_1V, FOVI_1MA, RELAY_ON);

    // --- TP2P_BIAS (FPVI10) ---
    FP_BIAS.Set(FV, 0.3, FPVI10_1V, FPVI10_1MA, RELAY_ON);
    FP_BIAS.Set(FV, 0.3, FPVI10_1V, FPVI10_10UA, RELAY_ON);
    delay_ms(3);
    FP_BIAS.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_bias[i] = FP_BIAS.GetMeasResult(i, MIRET);
        TP2P_BIAS->SetTestResult(i, 0, leak_bias[i] * 1E6);
    }
    FP_BIAS.Set(FV, 0.3, FPVI10_1V, FPVI10_1MA, RELAY_ON);
    FP_BIAS.Set(FV, 0, FPVI10_1V, FPVI10_1MA, RELAY_ON);

    // --- TP2P_VCC ---
    FO_VCC.Set(FV, 0.3, FOVI_1V, FOVI_10MA, RELAY_ON);
    FO_VCC.Set(FV, 0.3, FOVI_1V, FOVI_10UA, RELAY_ON);
    delay_ms(1);
    FO_VCC.MeasureVI(2000, 15);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_vcc[i] = FO_VCC.GetMeasResult(i, MIRET);
        TP2P_VCC->SetTestResult(i, 0, leak_vcc[i] * 1E6);
    }
    FO_VCC.Set(FV, 0.3, FOVI_1V, FOVI_10MA, RELAY_ON);
    FO_VCC.Set(FV, 0, FOVI_1V, FOVI_10MA, RELAY_ON);

    // --- TP2P_MODE ---
    FO_MODE.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_MODE.Set(FV, 0.3, FOVI_1V, FOVI_10UA, RELAY_ON);
    delay_ms(5);
    FO_MODE.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_mode[i] = FO_MODE.GetMeasResult(i, MIRET);
        TP2P_MODE->SetTestResult(i, 0, leak_mode[i] * 1E6);
    }
    FO_MODE.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_MODE.Set(FV, 0, FOVI_1V, FOVI_1MA, RELAY_ON);

    // --- TP2P_SYNC_SPS ---
    FO_SYNC_SPS.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_SYNC_SPS.Set(FV, 0.3, FOVI_1V, FOVI_10UA, RELAY_ON);
    delay_ms(3);
    FO_SYNC_SPS.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_sync[i] = FO_SYNC_SPS.GetMeasResult(i, MIRET);
        TP2P_SYNC_SPS->SetTestResult(i, 0, leak_sync[i] * 1E6);
    }
    FO_SYNC_SPS.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_SYNC_SPS.Set(FV, 0, FOVI_1V, FOVI_1MA, RELAY_ON);

    // --- TP2P_FREQ ---
    FO_FREQ.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_FREQ.Set(FV, 0.3, FOVI_1V, FOVI_1UA, RELAY_ON);
    delay_ms(2);
    FO_FREQ.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_freq[i] = FO_FREQ.GetMeasResult(i, MIRET);
        TP2P_FREQ->SetTestResult(i, 0, leak_freq[i] * 1E6);
    }
    FO_FREQ.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_FREQ.Set(FV, 0, FOVI_1V, FOVI_1MA, RELAY_ON);

    // Step 2: Switch relays for second group (SENP, SENN, FB)
    Cbit.SetOn(K4_F0xSENN, K5_FOxSENP, K7_FOxFB, K8_FOxITH, K12_F0xBST,
               K13_FOxLSG, K14_FPxBIAS, K20_FOxMODE, K23_FOxSYNC_SPS, -1);
    delay_ms(2);

    // --- TP2P_SENP ---
    FO_SENP.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_SENP.Set(FV, 0.3, FOVI_1V, FOVI_1UA, RELAY_ON);
    delay_ms(2);
    FO_SENP.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_senp[i] = FO_SENP.GetMeasResult(i, MIRET);
        TP2P_SENP->SetTestResult(i, 0, leak_senp[i] * 1E6);
    }
    FO_SENP.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_SENP.Set(FV, 0, FOVI_1V, FOVI_1MA, RELAY_ON);

    // --- TP2P_SENN ---
    FO_SENN.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_SENN.Set(FV, 0.3, FOVI_1V, FOVI_1UA, RELAY_ON);
    delay_ms(1);
    FO_SENN.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_senn[i] = FO_SENN.GetMeasResult(i, MIRET);
        TP2P_SENN->SetTestResult(i, 0, leak_senn[i] * 1E6);
    }
    FO_SENN.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_SENN.Set(FV, 0, FOVI_1V, FOVI_1MA, RELAY_ON);

    // --- TP2P_FB ---
    FO_FB.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_FB.Set(FV, 0.3, FOVI_1V, FOVI_1UA, RELAY_ON);
    delay_ms(1);
    FO_FB.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_fb[i] = FO_FB.GetMeasResult(i, MIRET);
        TP2P_FB->SetTestResult(i, 0, leak_fb[i] * 1E6);
    }
    FO_FB.Set(FV, 0.3, FOVI_1V, FOVI_1MA, RELAY_ON);
    FO_FB.Set(FV, 0, FOVI_1V, FOVI_1MA, RELAY_ON);

    // Power Off all pins
    FO_HSG.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    FO_SW.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    FO_SS.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    FO_ITH.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    FO_EN.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    FO_BST.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    FO_LSG.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    FO_SUP.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    FP_BIAS.Set(FV, 0, FPVI10_1V, FPVI10_10UA, RELAY_OFF);
    FO_VCC.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    FO_MODE.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    FO_SYNC_SPS.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    FO_FREQ.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    FO_SENP.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    FO_SENN.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    FO_FB.Set(FV, 0, FOVI_1V, FOVI_10UA, RELAY_OFF);
    Cbit.SetOn(-1);

    return 0;
}


//=========================================================================
// PTP_POWER_LEAKAGE_TEST - Power pin leakage under normal operating voltage
// Method: Force 12V on power pins (SENP, SENN, SUP, BIAS), measure leakage
// This is a supplementary test to PTP for high-voltage pins
//=========================================================================
DUT_API int PTP_POWER_LEAKAGE_TEST(short funcindex, LPCTSTR funclabel)
{
    //{{AFX_STS_PARAM_PROTOTYPES
    CParam *PWR_LEAK_SENP = StsGetParam(funcindex, "PWR_LEAK_SENP");
    CParam *PWR_LEAK_SENN = StsGetParam(funcindex, "PWR_LEAK_SENN");
    CParam *PWR_LEAK_SUP = StsGetParam(funcindex, "PWR_LEAK_SUP");
    CParam *PWR_LEAK_BIAS = StsGetParam(funcindex, "PWR_LEAK_BIAS");
    //}}AFX_STS_PARAM_PROTOTYPES

    double leak_senp[NUM_SITES] = {0};
    double leak_senn[NUM_SITES] = {0};
    double leak_sup[NUM_SITES] = {0};
    double leak_bias[NUM_SITES] = {0};

    // Close relays for power pins
    Cbit.SetOn(K4_F0xSENN, K5_FOxSENP, K14_FPxBIAS, -1);
    delay_ms(2);

    // --- SENP leakage @ 12V ---
    FO_SENP.Set(FV, 12, FOVI_50V, FOVI_100MA, RELAY_ON);
    FO_SENP.Set(FV, 12, FOVI_50V, FOVI_10UA, RELAY_ON);
    delay_ms(10);
    FO_SENP.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_senp[i] = FO_SENP.GetMeasResult(i, MIRET);
        PWR_LEAK_SENP->SetTestResult(i, 0, leak_senp[i] * 1E6);
    }
    FO_SENP.Set(FV, 0, FOVI_50V, FOVI_100MA, RELAY_ON);

    // --- SENN leakage @ 12V ---
    FO_SENN.Set(FV, 12, FOVI_50V, FOVI_100MA, RELAY_ON);
    FO_SENN.Set(FV, 12, FOVI_50V, FOVI_10UA, RELAY_ON);
    delay_ms(10);
    FO_SENN.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_senn[i] = FO_SENN.GetMeasResult(i, MIRET);
        PWR_LEAK_SENN->SetTestResult(i, 0, leak_senn[i] * 1E6);
    }
    FO_SENN.Set(FV, 0, FOVI_50V, FOVI_100MA, RELAY_ON);

    // --- SUP leakage @ 12V ---
    FO_SUP.Set(FV, 12, FOVI_50V, FOVI_100MA, RELAY_ON);
    FO_SUP.Set(FV, 12, FOVI_50V, FOVI_100UA, RELAY_ON);
    delay_ms(10);
    FO_SUP.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_sup[i] = FO_SUP.GetMeasResult(i, MIRET);
        PWR_LEAK_SUP->SetTestResult(i, 0, leak_sup[i] * 1E6);
    }
    FO_SUP.Set(FV, 0, FOVI_50V, FOVI_100MA, RELAY_ON);

    // --- BIAS leakage @ 12V ---
    FP_BIAS.Set(FV, 12, FPVI10_50V, FPVI10_100MA, RELAY_ON);
    FP_BIAS.Set(FV, 12, FPVI10_50V, FPVI10_100UA, RELAY_ON);
    delay_ms(10);
    FP_BIAS.MeasureVI(100, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        leak_bias[i] = FP_BIAS.GetMeasResult(i, MIRET);
        PWR_LEAK_BIAS->SetTestResult(i, 0, leak_bias[i] * 1E6);
    }
    FP_BIAS.Set(FV, 0, FPVI10_50V, FPVI10_100MA, RELAY_ON);

    // Power Off
    FO_SENP.Set(FV, 0, FOVI_50V, FOVI_100UA, RELAY_OFF);
    FO_SENN.Set(FV, 0, FOVI_50V, FOVI_100UA, RELAY_OFF);
    FO_SUP.Set(FV, 0, FOVI_50V, FOVI_100MA, RELAY_OFF);
    FP_BIAS.Set(FV, 0, FPVI10_50V, FPVI10_100MA, RELAY_OFF);
    Cbit.SetOn(-1);

    return 0;
}
