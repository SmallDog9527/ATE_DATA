"""
STS8200 / STS8300 测试程序解析器
从 test.cpp 提取：测试函数、源操作（Set）、测量段、继电器、I2C、AWG
返回结构化 JSON 供前端可视化渲染
"""
import re
import os
from typing import Any

# ── 量程选项 ──────────────────────────────────────────────────────────────

VRANGES = {
    "FOVI": ["FOVI_1V", "FOVI_2V", "FOVI_5V", "FOVI_10V", "FOVI_20V", "FOVI_50V"],
    "FPVI10": ["FPVI10_1V", "FPVI10_2V", "FPVI10_5V", "FPVI10_10V", "FPVI10_20V", "FPVI10_50V", "FPVI10_100V"],
    # STS8300
    "FOVIe": ["FOVIe_1V", "FOVIe_2V", "FOVIe_5V", "FOVIe_10V", "FOVIe_30V"],
    "DCM_PLUS": ["DCM_PLUS_1V", "DCM_PLUS_10V", "DCM_PLUS_100V"],
}
IRANGES = {
    "FOVI": ["FOVI_1UA", "FOVI_10UA", "FOVI_100UA", "FOVI_1MA", "FOVI_10MA", "FOVI_100MA", "FOVI_1A"],
    "FPVI10": ["FPVI10_10UA", "FPVI10_100UA", "FPVI10_1MA", "FPVI10_10MA", "FPVI10_100MA", "FPVI10_1A", "FPVI10_10A"],
    "FOVIe": ["FOVIe_1UA", "FOVIe_10UA", "FOVIe_100UA", "FOVIe_1MA", "FOVIe_10MA", "FOVIe_100MA", "FOVIe_1A"],
    "DCM_PLUS": ["DCM_PLUS_1UA", "DCM_PLUS_1MA", "DCM_PLUS_10MA", "DCM_PLUS_1A"],
}

ALL_RELAYS_STS8200 = [
    "K_CB30", "K_EN1", "K_EN2", "K_FB1R", "K_FB2R", "K_GND", "K_I2C",
    "K_LM1", "K_LM2", "K_O1", "K_OP_IN", "K_OUT1", "K_OUT1F", "K_OUT1R",
    "K_OUT1_T", "K_OUT2", "K_OUT2F", "K_OUT2R", "K_OUT2_T", "K_OUT_R2512",
    "K_SE1", "K_SE1R1", "K_SE2", "K_SEL", "K_SEN_R2", "K_VCC", "K_VIN",
    "K_VINK_FB1R", "K_nEN", "K_nER",
]
ALL_RELAYS_STS8300 = [
    "K_CB30", "K_CBITe1", "K_CBITe2", "K_EN1", "K_EN2", "K_FB1R", "K_FB2R",
    "K_GND", "K_I2C", "K_LM1", "K_LM2", "K_O1", "K_OP_IN", "K_OUT1",
    "K_OUT1F", "K_OUT1R", "K_OUT2", "K_OUT2F", "K_OUT2R", "K_SE1",
    "K_SE1R1", "K_SE2", "K_SEL", "K_VCC", "K_VIN",
]


def _detect_platform(lines: list[str]) -> str:
    """检测平台：STS8200 vs STS8300"""
    content = "\n".join(lines[:200])
    if "FOVIe" in content or "FPVIe" in content or "DCM_PLUS" in content or "HPSM" in content:
        return "STS8300"
    return "STS8200"


def _get_source_prefix(src: str) -> str:
    """从源名推断前缀，用于选择量程选项"""
    if "FPVI10" in src:
        return "FPVI10"
    if "FPVIe" in src:
        return "FPVI10"  # 复用结构
    if "FOVIe" in src:
        return "FOVIe"
    if "DCM" in src:
        return "DCM_PLUS"
    return "FOVI"


def parse_test_program(file_path: str) -> dict[str, Any]:
    """
    解析 STS8200/STS8300 测试程序，返回结构化数据。
    
    返回:
        {
            "platform": "STS8200" | "STS8300",
            "file_path": "...",
            "functions": [
                {
                    "name": "OpenShort_test",
                    "start_line": 197,
                    "end_line": 366,
                    "params": ["OS_IN", ...],
                    "measurements": [...],
                    "relays": ["K_CB30", ...],
                    "i2c_setup": [...],
                    "i2c_writes": [...],
                    "i2c_reads": [...],
                    "awg_ops": [...],
                    "arrays": [...],
                }
            ],
            "all_relays": [...],
            "vranges": {...},
            "iranges": {...},
        }
    """
    if not os.path.exists(file_path):
        return {"error": f"文件不存在: {file_path}"}
    
    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    
    platform = _detect_platform(lines)
    all_relays = ALL_RELAYS_STS8300 if platform == "STS8300" else ALL_RELAYS_STS8200
    
    # 找所有测试函数
    func_pattern = re.compile(r'^DUT_API\s+int\s+(\w+)\s*\(')
    funcs = []
    for i, line in enumerate(lines):
        m = func_pattern.match(line)
        if m:
            funcs.append({"name": m.group(1), "start_line": i + 1})
    
    # 计算每个函数的结束行
    for idx, f in enumerate(funcs):
        if idx + 1 < len(funcs):
            f["end_line"] = funcs[idx + 1]["start_line"] - 1
        else:
            f["end_line"] = len(lines)
    
    # 解析每个函数
    results = []
    for f in funcs:
        func_data = _parse_function(lines, f["start_line"], f["end_line"], f["name"])
        results.append(func_data)
    
    return {
        "platform": platform,
        "file_path": file_path,
        "functions": results,
        "all_relays": all_relays,
        "vranges": VRANGES,
        "iranges": IRANGES,
    }


def _parse_function(lines: list[str], start: int, end: int, name: str) -> dict[str, Any]:
    """解析单个测试函数"""
    func_lines = lines[start - 1:end]
    func_text = "".join(func_lines)
    
    # 参数列表
    params = re.findall(r'double\s+(\w+)\s*\[', func_text)
    params = list(dict.fromkeys(params))  # 去重保序
    
    # 所有 K_ 继电器
    relays = sorted(set(re.findall(r'\b(K_\w+)\b', func_text)))
    
    # 数组定义
    arrays = list(dict.fromkeys(re.findall(r'double\s+(\w+)\s*\[\d+\]', func_text)))
    
    # ── 解析源操作 ──
    measurements = []
    
    # 模式1: TestConfig 数组循环（OpenShort_test 模式）
    measurements.extend(_parse_testconfig_pattern(func_lines, start))
    
    # 模式2: 直接 Set 调用（VCC_UV_TEST 模式）
    measurements.extend(_parse_direct_set_pattern(func_lines, start))
    
    # 去重：按 source 去重，保留信息最全的
    seen = {}
    for m in measurements:
        src = m["source"]
        if src not in seen:
            seen[src] = m
        else:
            # 合并：保留有测量类型的
            if m.get("meas_type", "—") != "—" and seen[src].get("meas_type", "—") == "—":
                seen[src] = m
    measurements = list(seen.values())
    
    # ── I2C ──
    i2c_setup = _parse_i2c_setup(func_text)
    i2c_writes = _parse_i2c_writes(func_text)
    i2c_reads = _parse_i2c_reads(func_text)
    
    # ── AWG ──
    awg_ops = _parse_awg(func_text)
    
    return {
        "name": name,
        "start_line": start,
        "end_line": end,
        "params": params,
        "measurements": measurements,
        "relays": relays,
        "i2c_setup": i2c_setup,
        "i2c_writes": i2c_writes,
        "i2c_reads": i2c_reads,
        "awg_ops": awg_ops,
        "arrays": arrays,
    }


def _parse_testconfig_pattern(func_lines: list[str], start_line: int) -> list[dict]:
    """解析 TestConfig 数组循环模式"""
    results = []
    func_text = "".join(func_lines)
    
    # 检测是否有 TestConfig 数组
    tc_match = re.search(r'TestConfig\s+(\w+)\s*\[\s*(\d+)\s*\]\s*=\s*\{', func_text)
    if not tc_match:
        return results
    
    array_name = tc_match.group(1)
    array_size = int(tc_match.group(2))
    array_start = tc_match.start()
    
    # 提取数组内容
    brace_start = func_text.index('{', array_start)
    depth = 0
    brace_end = brace_start
    for i in range(brace_start, len(func_text)):
        if func_text[i] == '{':
            depth += 1
        elif func_text[i] == '}':
            depth -= 1
            if depth == 0:
                brace_end = i
                break
    array_content = func_text[brace_start + 1:brace_end]
    
    # 解析每个元素 {src, mode, value, vrange, irange, relay, meas_type, out_var, param}
    elements = re.findall(r'\{([^{}]+)\}', array_content)
    
    for elem in elements:
        parts = [p.strip().strip('"') for p in elem.split(',')]
        if len(parts) < 6:
            continue
        
        source = parts[0]
        mode = parts[1] if len(parts) > 1 else ""
        value = parts[2] if len(parts) > 2 else ""
        vrange = parts[3] if len(parts) > 3 else ""
        irange = parts[4] if len(parts) > 4 else ""
        relay = parts[5] if len(parts) > 5 else "RELAY_ON"
        meas_type = parts[6] if len(parts) > 6 else "MVRET"
        out_var = parts[7] if len(parts) > 7 else ""
        param = parts[8] if len(parts) > 8 else ""
        
        # 规范化
        relay = "RELAY_ON" if "ON" in relay.upper() else "RELAY_OFF"
        meas_label = "测电压" if "MVRET" in meas_type else ("测电流" if "MIRET" in meas_type else "—")
        
        results.append({
            "source": source,
            "meas_type": meas_type.strip(),
            "meas_label": meas_label,
            "set": {
                "mode": mode.strip(),
                "value": value.strip(),
                "vrange": vrange.strip(),
                "irange": irange.strip(),
                "relay": relay,
            },
            "out_var": out_var.strip(),
            "param": param.strip(),
            "role": "测量",
            "line": start_line,  # TestConfig 模式没有精确行号
        })
    
    return results


def _parse_direct_set_pattern(func_lines: list[str], start_line: int) -> list[dict]:
    """解析直接 Set 调用模式"""
    results = []
    
    # 匹配 .Set(FV/FI, value, vrange, irange, relay)
    set_re = re.compile(
        r'(\w+)\.Set\s*\(\s*'
        r'(FV|FI)\s*,\s*'
        r'([^,]+)\s*,\s*'
        r'(\w+)\s*,\s*'
        r'(\w+)\s*,\s*'
        r'(RELAY_ON|RELAY_OFF|K_\w+\s*\|.*?|K_\w+)'
        r'[^)]*\)'
    )
    
    # 测量类型：查找 GetMeasResult / MVRET / MIRET
    meas_re = re.compile(r'(\w+)\.GetMeasResult|MVRET|MIRET')
    
    # 触发测量
    trig_re = re.compile(r'(\w+)\.SetTrigMeas')
    
    # AWG 斜坡
    awg_re = re.compile(r'(\w+)\.SetAWG|(\w+)\.ArbRamp')
    
    func_text = "".join(func_lines)
    
    # 收集所有 Set 调用
    set_calls = []
    for i, line in enumerate(func_lines):
        for m in set_re.finditer(line):
            source = m.group(1)
            mode = m.group(2)
            value = m.group(3).strip()
            vrange = m.group(4).strip()
            irange = m.group(5).strip()
            relay_raw = m.group(6).strip()
            relay = "RELAY_ON" if "ON" in relay_raw.upper() else "RELAY_OFF"
            
            abs_line = start_line + i
            set_calls.append({
                "source": source,
                "mode": mode,
                "value": value,
                "vrange": vrange,
                "irange": irange,
                "relay": relay,
                "line": abs_line,
                "line_idx": i,
            })
    
    # 检测每个源的测量类型和角色
    source_info = {}  # source -> {meas_type, role, out_var, param}
    
    for m in meas_re.finditer(func_text):
        src = m.group(1) if m.group(1) else ""
        if src:
            if src not in source_info:
                source_info[src] = {"meas_type": "MVRET", "role": "测量"}
    
    for m in trig_re.finditer(func_text):
        src = m.group(1)
        if src not in source_info:
            source_info[src] = {"meas_type": "MVRET", "role": "触发测量"}
        else:
            source_info[src]["role"] = "触发测量"
    
    for m in awg_re.finditer(func_text):
        src = m.group(1) or m.group(2)
        if src not in source_info:
            source_info[src] = {"meas_type": "—", "role": "AWG扫描"}
        else:
            source_info[src]["role"] = "AWG扫描"
    
    # 输出数组赋值：vin[i] = xxx.GetMeasResult()
    out_var_re = re.compile(r'(\w+)\s*\[\s*\w+\s*\]\s*=\s*(\w+)\.GetMeasResult')
    for m in out_var_re.finditer(func_text):
        out_var = m.group(1)
        src = m.group(2)
        if src not in source_info:
            source_info[src] = {"meas_type": "MVRET", "role": "测量"}
        source_info[src]["out_var"] = out_var
    
    # 按源分组，取第一次 Set
    seen_sources = {}
    for sc in set_calls:
        src = sc["source"]
        if src not in seen_sources:
            seen_sources[src] = sc
    
    for src, sc in seen_sources.items():
        info = source_info.get(src, {"meas_type": "—", "role": "偏置"})
        # 如果有多次 Set 且不是测量/触发，可能是钳位
        set_count = sum(1 for s in set_calls if s["source"] == src)
        if info["role"] == "偏置" and sc["mode"] == "FI" and sc["value"] in ("0", "0.0", "0"):
            info["role"] = "钳位"
        
        meas_label = "测电压" if info.get("meas_type") == "MVRET" else (
            "测电流" if info.get("meas_type") == "MIRET" else "—"
        )
        
        results.append({
            "source": src,
            "meas_type": info.get("meas_type", "—"),
            "meas_label": meas_label,
            "set": {
                "mode": sc["mode"],
                "value": sc["value"],
                "vrange": sc["vrange"],
                "irange": sc["irange"],
                "relay": sc["relay"],
                "line": sc["line"],
            },
            "out_var": info.get("out_var", ""),
            "param": "",
            "role": info.get("role", "偏置"),
            "set_count": set_count,
            "line": sc["line"],
        })
    
    return results


def _parse_i2c_setup(text: str) -> list[dict]:
    """解析 I2C 设置"""
    results = []
    for m in re.finditer(r'I2CSet\s*\(\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^,]+)\s*,\s*([^,)]+)', text):
        results.append({
            "period": m.group(1).strip(),
            "vih": m.group(2).strip(),
            "vil": m.group(3).strip(),
            "voh": m.group(4).strip(),
            "vol": m.group(5).strip(),
        })
    return results


def _parse_i2c_writes(text: str) -> list[dict]:
    """解析 I2C 写入"""
    results = []
    for m in re.finditer(r'I2CWriteData\s*\(\s*(\w+)\s*,\s*(\w+)\s*,\s*(\w+)\s*,\s*[^)]*\)', text):
        results.append({
            "slave": m.group(1),
            "reg": m.group(2),
            "data": m.group(3),
        })
    return results


def _parse_i2c_reads(text: str) -> list[dict]:
    """解析 I2C 读取"""
    results = []
    for m in re.finditer(r'I2CReadData\s*\(\s*(\w+)\s*,\s*(\w+)\s*,\s*[^)]*\)', text):
        results.append({
            "slave": m.group(1),
            "reg": m.group(2),
        })
    return results


def _parse_awg(text: str) -> list[dict]:
    """解析 AWG 斜坡操作"""
    results = []
    for m in re.finditer(r'ArbRamp\s*\(\s*([^,]+)\s*,\s*([^,]+)\s*,', text):
        results.append({
            "start": m.group(1).strip(),
            "end": m.group(2).strip(),
        })
    return results
