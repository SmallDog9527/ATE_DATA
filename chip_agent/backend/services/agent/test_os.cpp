#include "stdafx.h"
#include "math.h"
#include "Config.h"

// IP601
// TESTER:STS8200
// CONFIG:4*FPVI10+8*FOVI+1*DIO+1*CBIT128+1*QTMU_PLUS
// OS_TEST_PROGRAM V01
// 1 Open/Short test for all 16 pins
// 2 Power-up test (VCC voltage check)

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
// CONTINUITY_TEST - Open/Short test for all 16 pins
// Method: Force -1mA into each pin, measure voltage
// Pass: -1.5V < V < -0.2V (diode drop indicates good connection)
//=========================================================================
DUT_API int CONTINUITY_TEST(short funcindex, LPCTSTR funclabel)
{
    //{{AFX_STS_PARAM_PROTOTYPES
    CParam *OS_HSG = StsGetParam(funcindex, "OS_HSG");
    CParam *OS_SW = StsGetParam(funcindex, "OS_SW");
    CParam *OS_SS = StsGetParam(funcindex, "OS_SS");
    CParam *OS_SENN = StsGetParam(funcindex, "OS_SENN");
    CParam *OS_SENP = StsGetParam(funcindex, "OS_SENP");
    CParam *OS_FB = StsGetParam(funcindex, "OS_FB");
    CParam *OS_ITH = StsGetParam(funcindex, "OS_ITH");
    CParam *OS_EN = StsGetParam(funcindex, "OS_EN");
    CParam *OS_FREQ = StsGetParam(funcindex, "OS_FREQ");
    CParam *OS_SYNC_SPS = StsGetParam(funcindex, "OS_SYNC_SPS");
    CParam *OS_MODE = StsGetParam(funcindex, "OS_MODE");
    CParam *OS_VCC = StsGetParam(funcindex, "OS_VCC");
    CParam *OS_SUP = StsGetParam(funcindex, "OS_SUP");
    CParam *OS_BIAS = StsGetParam(funcindex, "OS_BIAS");
    CParam *OS_LSG = StsGetParam(funcindex, "OS_LSG");
    CParam *OS_BST = StsGetParam(funcindex, "OS_BST");
    //}}AFX_STS_PARAM_PROTOTYPES

    double adresult_HSG[NUM_SITES] = {0};
    double adresult_SW[NUM_SITES] = {0};
    double adresult_SS[NUM_SITES] = {0};
    double adresult_SUP[NUM_SITES] = {0};
    double adresult_LSG[NUM_SITES] = {0};
    double adresult_BST[NUM_SITES] = {0};
    double adresult_ITH[NUM_SITES] = {0};
    double adresult_EN[NUM_SITES] = {0};
    double adresult_FREQ[NUM_SITES] = {0};
    double adresult_SYNC_SPS[NUM_SITES] = {0};
    double adresult_MODE[NUM_SITES] = {0};
    double adresult_VCC[NUM_SITES] = {0};
    double adresult_BIAS[NUM_SITES] = {0};
    double adresult_SENN[NUM_SITES] = {0};
    double adresult_SENP[NUM_SITES] = {0};
    double adresult_FB[NUM_SITES] = {0};

    // Step 1: Close relays for first group of pins
    Cbit.SetOn(K1_FOxHSG, K2_FOxSW_FP0LxSW, K3_F0xSS, K8_FOxITH, K12_F0xBST, K13_FOxLSG, K14_FPxBIAS, K20_FOxMODE, K23_FOxSYNC_SPS, -1);
    delay_ms(3);

    // Pre-charge all pins to 0V
    fovi0.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);
    fovi1.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);
    fovi2.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);
    fovi3.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);
    fovi4.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);
    fovi5.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);
    fovi6.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);
    fovi7.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);
    fovi32.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);
    fovi33.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);
    fovi34.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);
    fovi35.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);
    fpvi1.Set(FV, 0, FPVI10_10V, FPVI10_10MA, RELAY_ON);

    // --- OS_HSG ---
    FO_HSG.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(5);
    FO_HSG.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_HSG[i] = FO_HSG.GetMeasResult(i, MVRET);
    FO_HSG.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // --- OS_SW ---
    FO_SW.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(1);
    FO_SW.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_SW[i] = FO_SW.GetMeasResult(i, MVRET);
    FO_SW.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // --- OS_SS ---
    FO_SS.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(1);
    FO_SS.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_SS[i] = FO_SS.GetMeasResult(i, MVRET);
    FO_SS.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // --- OS_SUP ---
    FO_SUP.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(1);
    FO_SUP.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_SUP[i] = FO_SUP.GetMeasResult(i, MVRET);
    FO_SUP.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // --- OS_LSG ---
    FO_LSG.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(1);
    FO_LSG.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_LSG[i] = FO_LSG.GetMeasResult(i, MVRET);
    FO_LSG.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // --- OS_BST ---
    FO_BST.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(1);
    FO_BST.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_BST[i] = FO_BST.GetMeasResult(i, MVRET);
    FO_BST.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // --- OS_ITH ---
    FO_ITH.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(1);
    FO_ITH.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_ITH[i] = FO_ITH.GetMeasResult(i, MVRET);
    FO_ITH.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // --- OS_EN ---
    FO_EN.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(1);
    FO_EN.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_EN[i] = FO_EN.GetMeasResult(i, MVRET);
    FO_EN.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // --- OS_FREQ ---
    FO_FREQ.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(1);
    FO_FREQ.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_FREQ[i] = FO_FREQ.GetMeasResult(i, MVRET);
    FO_FREQ.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // --- OS_SYNC_SPS ---
    FO_SYNC_SPS.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(1);
    FO_SYNC_SPS.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_SYNC_SPS[i] = FO_SYNC_SPS.GetMeasResult(i, MVRET);
    FO_SYNC_SPS.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // --- OS_MODE ---
    FO_MODE.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(1);
    FO_MODE.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_MODE[i] = FO_MODE.GetMeasResult(i, MVRET);
    FO_MODE.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // --- OS_VCC ---
    FO_VCC.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(1);
    FO_VCC.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_VCC[i] = FO_VCC.GetMeasResult(i, MVRET);
    FO_VCC.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // --- OS_BIAS (FPVI10) ---
    FP_BIAS.Set(FI, -1E-3, FPVI10_2V, FPVI10_10MA, RELAY_ON);
    delay_ms(1);
    FP_BIAS.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_BIAS[i] = FP_BIAS.GetMeasResult(i, MVRET);
    FP_BIAS.Set(FV, 0, FPVI10_2V, FPVI10_10MA, RELAY_ON);
    delay_ms(1);

    // Step 2: Switch relays for second group (SENP, SENN, FB share FOVI channels)
    Cbit.SetOn(K4_F0xSENN, K5_FOxSENP, K7_FOxFB, K8_FOxITH, K12_F0xBST, K13_FOxLSG, K14_FPxBIAS, K20_FOxMODE, K23_FOxSYNC_SPS, -1);
    delay_ms(2);

    // --- OS_SENP ---
    FO_SENP.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(1);
    FO_SENP.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_SENP[i] = FO_SENP.GetMeasResult(i, MVRET);
    FO_SENP.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // --- OS_SENN ---
    FO_SENN.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(1);
    FO_SENN.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_SENN[i] = FO_SENN.GetMeasResult(i, MVRET);
    FO_SENN.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // --- OS_FB ---
    FO_FB.Set(FI, -1E-3, FOVI_2V, FOVI_10MA, RELAY_ON);
    delay_ms(1);
    FO_FB.MeasureVI(10, 10);
    for (int i = 0; i < NUM_SITES; i++)
        adresult_FB[i] = FO_FB.GetMeasResult(i, MVRET);
    FO_FB.Set(FV, 0, FOVI_2V, FOVI_10MA, RELAY_ON);

    // Set test results for all pins
    for (int i = 0; i < NUM_SITES; i++)
    {
        OS_HSG->SetTestResult(i, 0, adresult_HSG[i]);
        OS_SW->SetTestResult(i, 0, adresult_SW[i]);
        OS_SS->SetTestResult(i, 0, adresult_SS[i]);
        OS_SENN->SetTestResult(i, 0, adresult_SENN[i]);
        OS_SENP->SetTestResult(i, 0, adresult_SENP[i]);
        OS_FB->SetTestResult(i, 0, adresult_FB[i]);
        OS_ITH->SetTestResult(i, 0, adresult_ITH[i]);
        OS_EN->SetTestResult(i, 0, adresult_EN[i]);
        OS_FREQ->SetTestResult(i, 0, adresult_FREQ[i]);
        OS_SYNC_SPS->SetTestResult(i, 0, adresult_SYNC_SPS[i]);
        OS_MODE->SetTestResult(i, 0, adresult_MODE[i]);
        OS_VCC->SetTestResult(i, 0, adresult_VCC[i]);
        OS_SUP->SetTestResult(i, 0, adresult_SUP[i]);
        OS_BIAS->SetTestResult(i, 0, adresult_BIAS[i]);
        OS_LSG->SetTestResult(i, 0, adresult_LSG[i]);
        OS_BST->SetTestResult(i, 0, adresult_BST[i]);
    }

    // Power Off all pins
    FO_HSG.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SW.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SUP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_LSG.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_BST.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_ITH.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_EN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_FREQ.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SYNC_SPS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_MODE.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_VCC.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FP_BIAS.Set(FV, 0, FPVI10_10V, FPVI10_10MA, RELAY_OFF);
    Cbit.SetOn(-1);

    return 0;
}


//=========================================================================
// POWER_UP_TEST - Power up the chip and verify VCC LDO output
// Method: Apply VIN=12V, BIAS=5.5V, EN=5V, check VCC=5.5V +/- 0.3V
//=========================================================================
DUT_API int POWER_UP_TEST(short funcindex, LPCTSTR funclabel)
{
    //{{AFX_STS_PARAM_PROTOTYPES
    CParam *VCC_PowerUp = StsGetParam(funcindex, "VCC_PowerUp");
    CParam *IQ_PowerUp = StsGetParam(funcindex, "IQ_PowerUp");
    //}}AFX_STS_PARAM_PROTOTYPES

    double vcc_volt[NUM_SITES] = {0};
    double iq_vcc[NUM_SITES] = {0};

    // Close relays for power-up configuration
    Cbit.SetOn(K2_FOxSW_FP0LxSW, K5_FOxSENP, K6_SENNx5OHMxSENP, K7_FOxFB, K12_F0xBST,
               K14_FPxBIAS, K15_CAPxBIAS, K19_CAPxVCC, K20_FOxMODE, K23_FOxSYNC_SPS, -1);
    delay_ms(2);

    // Set up initial conditions (all 0V first)
    FO_EN.Set(FV, 0, FOVI_10V, FOVI_100MA, RELAY_ON);
    FP_BIAS.Set(FV, 0, FPVI10_20V, FPVI10_100MA, RELAY_ON);
    FO_SUP.Set(FV, 0, FOVI_20V, FOVI_100MA, RELAY_ON);
    FO_SYNC_SPS.Set(FV, 0, FOVI_10V, FOVI_100MA, RELAY_ON);
    FO_MODE.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_FREQ.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SENP.Set(FV, 0, FOVI_20V, FOVI_10MA, RELAY_ON);
    FO_SW.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_BST.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_FB.Set(FV, 0, FOVI_5V, FOVI_1MA, RELAY_ON);
    FO_VCC.Set(FV, 0, FOVI_10V, FOVI_1MA, RELAY_ON);

    // Ramp up BIAS supply
    FP_BIAS.Set(FV, 5.5, FPVI10_20V, FPVI10_100MA, RELAY_ON, 0.5);

    // Ramp up SENP (VIN)
    FO_SENP.Set(FV, 12, FOVI_20V, FOVI_10MA, RELAY_ON, 1);
    delay_ms(2);

    // Enable the chip (EN high)
    FO_EN.Set(FV, 5, FOVI_10V, FOVI_100MA, RELAY_ON, 0.3);
    delay_ms(5);

    // Set VCC to measure mode (force 0V, high impedance current sense)
    FO_VCC.Set(FV, 0, FOVI_10V, FOVI_1MA, RELAY_ON);
    delay_ms(2);
    FO_VCC.Set(FV, 5.5, FOVI_10V, FOVI_1MA, RELAY_ON, 0.5);
    delay_ms(2);
    FO_VCC.Set(FV, 5.5, FOVI_10V, FOVI_100UA, RELAY_ON);
    delay_ms(3);

    // Measure VCC voltage and current
    FO_VCC.MeasureVI(50, 10);
    for (int i = 0; i < NUM_SITES; i++)
    {
        vcc_volt[i] = FO_VCC.GetMeasResult(i, MVRET);
        iq_vcc[i] = FO_VCC.GetMeasResult(i, MIRET) * 1e6;
        VCC_PowerUp->SetTestResult(i, 0, vcc_volt[i]);
        IQ_PowerUp->SetTestResult(i, 0, iq_vcc[i]);
    }

    // Power Down sequence
    FO_VCC.Set(FV, 0, FOVI_10V, FOVI_1MA, RELAY_ON, 0.5);
    FO_EN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SENP.Set(FV, 0, FOVI_20V, FOVI_10MA, RELAY_ON, 0.5);
    FO_SW.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_FB.Set(FV, 0, FOVI_5V, FOVI_1MA, RELAY_ON);
    FO_SUP.Set(FV, 0, FOVI_20V, FOVI_100MA, RELAY_ON);
    FO_BST.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_FREQ.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_SYNC_SPS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FO_MODE.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_ON);
    FP_BIAS.Set(FV, 0, FPVI10_10V, FPVI10_100MA, RELAY_ON, 0.5);
    delay_ms(1);

    // Disconnect all
    FO_SENP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SW.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_FB.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SUP.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_BST.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_EN.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_FREQ.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_SYNC_SPS.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_MODE.Set(FV, 0, FOVI_10V, FOVI_10MA, RELAY_OFF);
    FO_VCC.Set(FV, 0, FOVI_10V, FOVI_1MA, RELAY_OFF);
    FP_BIAS.Set(FV, 0, FPVI10_10V, FPVI10_100MA, RELAY_OFF);
    Cbit.SetOn(-1);

    return 0;
}
