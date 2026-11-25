"""
STS8200/STS8300 测试程序回写器
按行号精确修改 .Set() 调用参数，生成 diff
"""
import re
import os
import difflib
from typing import Any


def apply_changes(
    file_path: str,
    changes: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    按行号回写修改到 test.cpp。
    
    参数:
        file_path: test.cpp 路径
        changes: [
            {
                "type": "set_param",
                "line": 1510,
                "source": "VIN_FPVI0",
                "field": "value",   # value | vrange | irange | relay
                "old_value": "5",
                "new_value": "3.3",
            },
            {
                "type": "relay_add",
                "function_line": 197,  # 函数起始行
                "relay": "K_VIN",
            },
            {
                "type": "relay_remove",
                "function_line": 197,
                "relay": "K_GND",
            },
        ]
    
    返回:
        {
            "success": True,
            "diff": "unified diff text",
            "changed_lines": [...],
            "output_path": "...",
        }
    """
    if not os.path.exists(file_path):
        return {"error": f"文件不存在: {file_path}"}
    
    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
        original_lines = f.readlines()
    
    modified_lines = [l for l in original_lines]  # 浅拷贝
    changed_lines = []
    
    for change in changes:
        if change["type"] == "set_param":
            line_num = change["line"]  # 1-indexed
            source = change["source"]
            field = change["field"]
            new_value = change["new_value"]
            
            if line_num < 1 or line_num > len(modified_lines):
                continue
            
            idx = line_num - 1
            old_line = modified_lines[idx]
            
            # 在该行找到 source.Set(...) 调用并替换指定字段
            new_line = _replace_set_field(old_line, source, field, new_value)
            if new_line != old_line:
                modified_lines[idx] = new_line
                changed_lines.append({
                    "line": line_num,
                    "old": old_line.rstrip(),
                    "new": new_line.rstrip(),
                })
        
        elif change["type"] == "relay_add":
            # 在函数体开头加一行继电器置位
            func_line = change["function_line"]
            relay = change["relay"]
            insert_idx = func_line  # 插入到函数声明后
            # 找函数体的第一个有效行
            for i in range(insert_idx, min(insert_idx + 10, len(modified_lines))):
                if "{" in modified_lines[i]:
                    insert_idx = i + 1
                    break
            modified_lines.insert(insert_idx, f"\t{relay} |= RELAY_ON;\n")
            changed_lines.append({
                "line": insert_idx + 1,
                "old": "",
                "new": f"\t{relay} |= RELAY_ON;",
            })
        
        elif change["type"] == "relay_remove":
            relay = change["relay"]
            func_start = change["function_line"]
            # 在函数范围内找包含该继电器的行
            for i in range(func_start - 1, min(func_start + 200, len(modified_lines))):
                line = modified_lines[i]
                if relay in line and "RELAY" in line:
                    # 注释掉该行
                    modified_lines[i] = f"// [REMOVED] {line.rstrip()}\n"
                    changed_lines.append({
                        "line": i + 1,
                        "old": line.rstrip(),
                        "new": f"// [REMOVED] {line.rstrip()}",
                    })
                    break
    
    # 生成 diff
    diff = difflib.unified_diff(
        [l.rstrip() + "\n" for l in original_lines],
        [l.rstrip() + "\n" for l in modified_lines],
        fromfile=f"{os.path.basename(file_path)} (原)",
        tofile=f"{os.path.basename(file_path)} (修改后)",
        lineterm="",
    )
    diff_text = "\n".join(diff)
    
    # 写到临时文件（不覆盖原文件）
    output_path = file_path.replace(".cpp", "_modified.cpp")
    with open(output_path, "w", encoding="utf-8") as f:
        f.writelines(modified_lines)
    
    return {
        "success": True,
        "diff": diff_text,
        "changed_lines": changed_lines,
        "output_path": output_path,
    }


def _replace_set_field(line: str, source: str, field: str, new_value: str) -> str:
    """
    在一行中找到 source.Set(FV/FI, value, vrange, irange, relay) 
    并替换指定字段。
    
    field: "value" | "vrange" | "irange" | "relay" | "mode"
    """
    # 匹配 source.Set(...) 调用
    pattern = re.compile(
        rf'({re.escape(source)}\.Set\s*\(\s*)'
        r'(FV|FI)\s*,\s*'          # mode
        r'([^,]+)\s*,\s*'           # value
        r'(\w+)\s*,\s*'             # vrange
        r'(\w+)\s*,\s*'             # irange
        r'([^)]+)'                  # relay
    )
    
    m = pattern.search(line)
    if not m:
        return line
    
    prefix = m.group(1)
    mode = m.group(2)
    value = m.group(3)
    vrange = m.group(4)
    irange = m.group(5)
    relay = m.group(6)
    
    field_map = {
        "mode": mode,
        "value": value,
        "vrange": vrange,
        "irange": irange,
        "relay": relay,
    }
    
    if field in field_map:
        field_map[field] = new_value
    
    new_set = f"{prefix}{field_map['mode']}, {field_map['value']}, {field_map['vrange']}, {field_map['irange']}, {field_map['relay']})"
    
    return line[:m.start()] + new_set + line[m.end():]
