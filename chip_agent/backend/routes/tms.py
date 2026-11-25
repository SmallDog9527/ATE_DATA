"""
TMS 路由 - Winner Solution 相关 API
"""
import time
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from models.schemas import TMSConfig, TMSQueryRequest, TMSAnalyzeRequest, TMSDownloadRequest
from services.tms_client import TMSClient

router = APIRouter(prefix="/api/tms", tags=["TMS"])

# 客户端缓存（按 baseUrl+username 分组，避免重复登录）
_client_cache: dict[str, tuple[TMSClient, float]] = {}
CLIENT_CACHE_TTL = 300  # 5分钟


def get_cached_client(base_url: str, username: str, password: str) -> TMSClient:
    """获取缓存的 TMS 客户端，过期则重建"""
    key = f"{base_url}:{username}"
    now = time.time()
    
    if key in _client_cache:
        client, created_at = _client_cache[key]
        if now - created_at < CLIENT_CACHE_TTL:
            return client
        del _client_cache[key]
    
    from services.tms_client import DEFAULT_USERNAME as _DU, DEFAULT_PASSWORD as _DP
    client = TMSClient(base_url, username or _DU, password or _DP)
    client.login()
    _client_cache[key] = (client, now)
    return client


@router.post("/test")
async def test_connection(config: TMSConfig):
    """测试 TMS 连接"""
    from services.tms_client import DEFAULT_USERNAME as _DU, DEFAULT_PASSWORD as _DP
    client = TMSClient(config.baseUrl, config.username or _DU, config.password or _DP)
    result = client.login()
    # 统一返回格式：{ok, data: {success, message}}
    return JSONResponse({
        "ok": result["ok"],
        "data": {
            "success": result["ok"],
            "message": result.get("msg", "") or result.get("error", "连接失败")
        }
    })


@router.get("/auto-account")
async def auto_account():
    """返回本机自动推导的 TMS 账号（whoami /upn 前缀，账号=密码）。
    供 TMS 页 webview 自动登录填充表单用；推导失败返回空用户名，前端回退手动登录。"""
    from services.tms_client import DEFAULT_USERNAME as _DU
    return JSONResponse({"ok": True, "username": _DU or ""})


@router.post("/login")
async def login(config: TMSConfig):
    """登录 TMS"""
    client = get_cached_client(config.baseUrl, config.username, config.password)
    result = {"ok": True, "msg": "已登录"} if client._logged_in else client.login()
    return JSONResponse({
        "ok": result["ok"],
        "data": {"msg": result.get("msg", "") or result.get("error", "")}
    })


@router.post("/query")
async def query(request: TMSQueryRequest):
    """查询 TMS 数据（自动翻页获取全部）"""
    client = get_cached_client(request.baseUrl, request.username, request.password)
    result = client.query_all(
        product=request.product,
        datatype=request.datatype,
    )
    return JSONResponse({
        "ok": result["ok"],
        "data": result.get("data", []),
        "total": result.get("total", 0),
        "error": result.get("error")
    })


@router.post("/stats")
async def stats(request: TMSQueryRequest):
    """获取统计数据（按批次分组、按日期排序）"""
    client = get_cached_client(request.baseUrl, request.username, request.password)
    result = client.query_all(
        product=request.product,
        datatype=request.datatype,
    )
    
    if not result["ok"]:
        return JSONResponse(result)
    
    rows = result.get("data", [])
    
    # 按批次分组
    lots = {}
    for row in rows:
        lot_id = row.get("lot", "unknown")
        if lot_id not in lots:
            lots[lot_id] = {
                "lot": lot_id,
                "product": row.get("product", ""),
                "program": row.get("program", ""),
                "tests": [],
                "total_pass": 0,
                "total_fail": 0,
                "dates": set(),
            }
        lots[lot_id]["tests"].append(row)
        try:
            lots[lot_id]["total_pass"] += int(row.get("pass", 0) or 0)
        except Exception:
            pass
        try:
            lots[lot_id]["total_fail"] += int(row.get("fail", 0) or 0)
        except Exception:
            pass
        if row.get("date"):
            lots[lot_id]["dates"].add(row["date"][:10])
    
    # 计算每个批次的 yield
    for lot_id, lot in lots.items():
        total = lot["total_pass"] + lot["total_fail"]
        lot["yield"] = round(lot["total_pass"] / total * 100, 2) if total > 0 else 0
        lot["dates"] = sorted(list(lot["dates"]))
        lot["total"] = total
    
    # 按日期排序的良率趋势
    date_yields = {}
    for row in rows:
        date = row.get("date", "")[:10]
        if date:
            if date not in date_yields:
                date_yields[date] = {"pass": 0, "fail": 0}
            try:
                date_yields[date]["pass"] += int(row.get("pass", 0) or 0)
            except Exception:
                pass
            try:
                date_yields[date]["fail"] += int(row.get("fail", 0) or 0)
            except Exception:
                pass
    
    trends = []
    for date in sorted(date_yields.keys()):
        d = date_yields[date]
        total = d["pass"] + d["fail"]
        trends.append({
            "date": date,
            "yield": round(d["pass"] / total * 100, 2) if total > 0 else 0,
            "pass": d["pass"],
            "fail": d["fail"],
        })
    
    # Top Fail 分析（按 dataSeq 统计）
    seq_fails = {}
    for row in rows:
        seq = row.get("dataSeq", "OTHER")
        if seq not in seq_fails:
            seq_fails[seq] = {"seq": seq, "fail": 0, "total": 0}
        try:
            seq_fails[seq]["fail"] += int(row.get("fail", 0) or 0)
        except Exception:
            pass
        try:
            seq_fails[seq]["total"] += int(row.get("pass", 0) or 0) + int(row.get("fail", 0) or 0)
        except Exception:
            pass
    
    top_fails = sorted(seq_fails.values(), key=lambda x: x["fail"], reverse=True)
    for item in top_fails:
        item["fail_rate"] = round(item["fail"] / item["total"] * 100, 2) if item["total"] > 0 else 0
    
    return JSONResponse({
        "ok": True,
        "data": {
            "lots": list(lots.values()),
            "trends": trends,
            "top_fails": top_fails,
            "total": result.get("total", 0),
            "pass": sum(l["total_pass"] for l in lots.values()),
            "fail": sum(l["total_fail"] for l in lots.values()),
            "yield": round(
                sum(l["total_pass"] for l in lots.values()) /
                max(sum(l["total_pass"] + l["total_fail"] for l in lots.values()), 1) * 100, 2
            ),
        }
    })


@router.post("/analyze")
async def analyze(request: TMSAnalyzeRequest):
    """分析 TMS 数据"""
    client = get_cached_client(request.baseUrl, request.username, request.password)
    result = client.analyze(
        chip=request.chip,
        datatype=request.datatype,
    )
    return JSONResponse({
        "ok": result["ok"],
        "data": {
            "report": result.get("report", ""),
            "total": result.get("total", 0),
            "groups": result.get("groups", [])
        },
        "error": result.get("error")
    })


@router.post("/download")
async def download(request: TMSDownloadRequest):
    """下载 TMS 数据"""
    client = get_cached_client(request.baseUrl, request.username, request.password)
    result = client.download(
        id=request.id,
        datatype=request.datatype,
    )
    return JSONResponse({
        "ok": result["ok"],
        "data": {
            "csvData": result.get("csvData", ""),
            "meta": result.get("meta", {}),
            "bins": result.get("bins", [])
        },
        "error": result.get("error")
    })
