"""
数据模型 - 请求/响应结构定义
"""
import os

from pydantic import BaseModel
from typing import Optional


def _default_tms_username():
    # 账号 = 邮箱前缀：whoami /upn 给 chunhui.luo@halomicro.com，取 @ 前缀。
    # 注意 USERNAME 环境变量在 AzureAD 机器是 "罗春辉ChuhuiLuo" 这种账户名，不是前缀。
    u = os.environ.get("TMS_USERNAME", "")
    if u:
        return u
    try:
        import subprocess
        upn = subprocess.run(["whoami", "/upn"], capture_output=True, text=True, timeout=5).stdout.strip()
        if "@" in upn:
            return upn.split("@", 1)[0].strip().lower()
    except Exception:
        pass
    return ""
class TMSConfig(BaseModel):
    baseUrl: str = os.environ.get("TMS_BASE_URL", "http://192.168.1.200:8085")
    username: str = _default_tms_username()
    password: str = os.environ.get("TMS_PASSWORD", "") or _default_tms_username()


class TMSQueryRequest(TMSConfig):
    product: str = ""
    datatype: str = "0"
    limit: int = 50


class TMSAnalyzeRequest(TMSConfig):
    chip: str = ""
    datatype: str = "0"


class TMSDownloadRequest(TMSConfig):
    id: str = ""
    datatype: str = "0"


class CodeGenRequest(BaseModel):
    chip: str
    tests: str = ""
    sites: int = 1


class ReportRequest(BaseModel):
    chip: str
    text: Optional[str] = None


class CheckRequest(BaseModel):
    code: str


class AnalyzeRequest(BaseModel):
    text: Optional[str] = None
