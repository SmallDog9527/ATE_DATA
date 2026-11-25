"""
测试程序可视化路由
- POST /api/test-program/parse  解析 test.cpp
- POST /api/test-program/apply  应用修改生成 diff
"""
import os
import sys
from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(prefix="/api/test-program", tags=["test-program"])


class ParseRequest(BaseModel):
    file_path: str


class ApplyRequest(BaseModel):
    file_path: str
    changes: list[dict]


@router.post("/parse")
async def parse_program(req: ParseRequest):
    """解析测试程序，返回结构化数据"""
    try:
        from services.test_parser import parse_test_program
        result = parse_test_program(req.file_path)
        if "error" in result:
            return {"error": result["error"]}
        return result
    except Exception as e:
        return {"error": f"解析失败: {str(e)}"}


@router.post("/apply")
async def apply_changes(req: ApplyRequest):
    """应用修改，生成 diff"""
    try:
        from services.test_writer import apply_changes as do_apply
        result = do_apply(req.file_path, req.changes)
        return result
    except Exception as e:
        return {"error": f"应用修改失败: {str(e)}"}
