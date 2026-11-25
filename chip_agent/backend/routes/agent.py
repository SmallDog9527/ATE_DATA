"""
Agent 路由 - 代码生成/报告/检查/数据分析
"""
import csv
import io
import re
from datetime import datetime
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from models.schemas import CodeGenRequest, ReportRequest, CheckRequest, AnalyzeRequest

router = APIRouter(prefix="/api", tags=["Agent"])

# 芯片模板
CHIP_TEMPLATES = {
    "HL850": {
        "desc": "Halo Micro Buck (HL850L225/HL850L220)",
        "tests": ["VIN_UVLO", "VOUT_1V8", "Efficiency", "Load_Regulation"],
    },
    "HL851": {
        "desc": "Dual Low-Side Switch (HL851L216/HL851L230)",
        "tests": ["RDSON", "Current_Limit", "Leakage", "TurnOn_Time"],
    },
    "HL7548": {
        "desc": "Sync Buck 2.3-5.5V 4MHz COT",
        "tests": ["VFB_Accuracy", "Efficiency_4MHz", "SoftStart", "OCP"],
    },
}


@router.get("/chips")
async def list_chips():
    """获取支持的芯片列表"""
    return JSONResponse(CHIP_TEMPLATES)


@router.post("/analyze")
async def analyze_data(text: str = None):
    """分析 CSV 数据"""
    if not text:
        return JSONResponse({"error": "请提供数据"}, status_code=400)

    try:
        reader = csv.DictReader(io.StringIO(text))
        rows = list(reader)
        if not rows:
            return JSONResponse({"error": "空数据"})

        headers = list(rows[0].keys())
        numeric_cols = []
        for h in headers:
            try:
                float(rows[0][h])
                numeric_cols.append(h)
            except Exception:
                pass

        stats = {}
        for col in numeric_cols:
            vals = [float(r[col]) for r in rows if r[col].strip()]
            if vals:
                stats[col] = {
                    "min": round(min(vals), 4),
                    "max": round(max(vals), 4),
                    "avg": round(sum(vals) / len(vals), 4),
                    "count": len(vals),
                }

        anomalies = {}
        for col in numeric_cols:
            vals = [float(r[col]) for r in rows if r[col].strip()]
            if len(vals) > 3:
                avg = sum(vals) / len(vals)
                std = (sum((v - avg) ** 2 for v in vals) / len(vals)) ** 0.5
                if std > 0:
                    outliers = [
                        {"row": i, "value": v}
                        for i, v in enumerate(vals)
                        if abs(v - avg) > 3 * std
                    ]
                    if outliers:
                        anomalies[col] = outliers[:5]

        return JSONResponse({
            "total_rows": len(rows),
            "columns": headers,
            "numeric_columns": numeric_cols,
            "statistics": stats,
            "anomalies": anomalies,
        })
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)


@router.post("/generate-code")
async def generate_code(request: CodeGenRequest):
    """生成测试代码"""
    chip_info = CHIP_TEMPLATES.get(request.chip, {"desc": "自定义芯片", "tests": []})
    test_list = [t.strip() for t in request.tests.split(",") if t.strip()]
    if not test_list:
        test_list = chip_info.get("tests", ["VIN_Test", "VOUT_Test"])

    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    code = f"""// ==========================================
// {request.chip} 测试程序 - 自动生成
// 生成时间: {now}
// 芯片描述: {chip_info['desc']}
// 站点数: {request.sites}
// ==========================================

#include "STS8200.h"

#define SITE_COUNT {request.sites}

void main() {{
    STS_Init();
    STS_SetSiteCount(SITE_COUNT);
"""
    for test in test_list:
        code += f"""
    // --- {test} ---
    RunTest("{test}", Test_{test});
    STS_LogResult("{test}");
"""
    code += """
    STS_PrintSummary();
    STS_Close();
}

"""
    for test in test_list:
        code += f"""
// Test: {test}
void Test_{test}() {{
    double result = 0.0;
    double limit_low = 0.0;
    double limit_high = 0.0;
    STS_ForceVI(VI_CH1, 3.3, 0.1);
    STS_Wait(5);
    result = STS_Measure(MEAS_CH1);
    if (result >= limit_low && result <= limit_high) {{
        STS_SetPass();
    }} else {{
        STS_SetFail();
    }}
    STS_LogValue("{test}", result, limit_low, limit_high);
}}
"""
    return JSONResponse({"code": code, "chip": request.chip, "tests": test_list})


@router.post("/generate-report")
async def generate_report(request: ReportRequest):
    """生成测试报告"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    md = f"""# {request.chip} 测试报告

**生成时间**: {now}

---

## 1. 测试概述

| 项目 | 内容 |
|------|------|
| 芯片型号 | {request.chip} |

## 2. 说明

{request.text or '无附加数据'}

---

*报告由芯片 Agent 自动生成*
"""
    return JSONResponse({"report": md, "format": "markdown"})


@router.post("/check-code")
async def check_code(request: CheckRequest):
    """检查测试程序"""
    issues = []
    warnings = []

    if re.search(r'Sleep\(\d+\)', request.code):
        for m in re.finditer(r'Sleep\((\d+)\)', request.code):
            val = int(m.group(1))
            if val < 30:
                warnings.append(f"Sleep({val}) 可能太短，建议≥30ms")

    if re.search(r'TRIG(?:GER)?:STATE\?', request.code):
        warnings.append("检测到 TRIGGER:STATE? 轮询，AUTO模式不建议使用")

    if re.search(r'(new\s+|malloc\s*\()', request.code):
        issues.append("使用了 new/malloc，建议用智能指针")

    if "STS_Init" not in request.code:
        issues.append("缺少 STS_Init() 初始化")
    if "STS_Close" not in request.code:
        issues.append("缺少 STS_Close() 清理")

    return JSONResponse({
        "issues": issues,
        "warnings": warnings,
        "total_problems": len(issues) + len(warnings),
        "score": "OK" if len(issues) == 0 else "REVIEW",
    })
