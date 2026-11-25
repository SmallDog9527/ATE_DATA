"""
TMS (Winner Solution) 客户端模块
负责与 Winner Solution 系统的所有 HTTP 通信
"""
import os
import re
import base64
import requests
from typing import Optional
from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import padding

# 默认配置
DEFAULT_BASE_URL = os.environ.get("TMS_BASE_URL", "http://192.168.1.200:8085")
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
DEFAULT_USERNAME = _default_tms_username()
# TMS 初始密码 = 账号本身（邮箱前缀）；改过密码的用户在设置里覆盖
DEFAULT_PASSWORD = os.environ.get("TMS_PASSWORD", "") or _default_tms_username()


class TMSClient:
    """Winner Solution TMS 系统客户端"""

    def __init__(self, base_url: str = DEFAULT_BASE_URL, 
                 username: str = DEFAULT_USERNAME, 
                 password: str = DEFAULT_PASSWORD):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.session = requests.Session()
        self._logged_in = False

    def _encrypt_password(self, password: str, pubkey_base64: str) -> str:
        """使用 RSA 公钥加密密码（PEM 格式）

        加密失败时**必须抛错**，不能回退明文——否则密码会以明文发到 TMS 服务端，
        属于静默的安全降级（另一份实现 backend/services/agent/tms_client.py 已是抛错行为，
        此处对齐，避免同一输入在两处行为不一致）。
        """
        try:
            # 关键修复：公钥需要包装成 PEM 格式
            pubkey_pem = "-----BEGIN PUBLIC KEY-----\n" + pubkey_base64 + "\n-----END PUBLIC KEY-----"
            public_key = serialization.load_pem_public_key(pubkey_pem.encode())
            # 加密密码
            encrypted = public_key.encrypt(
                password.encode('utf-8'),
                padding.PKCS1v15()
            )
            # 返回 base64 编码的加密结果
            return base64.b64encode(encrypted).decode('utf-8')
        except Exception as e:
            raise ValueError(f"密码加密失败，已中止登录（不会回退明文）: {e}") from e

    def login(self) -> dict:
        """登录 Winner Solution"""
        try:
            # 1. 获取登录页面和 publickey
            login_page_res = self.session.get(
                f"{self.base_url}/newlogin.do", timeout=10
            )
            pk_match = re.search(
                r'id="publickey"[^>]*value="([^"]+)"', login_page_res.text
            )
            if not pk_match:
                return {"ok": False, "error": "无法获取 publickey"}

            pubkey = pk_match.group(1)

            # 2. RSA 加密密码
            encrypted_password = self._encrypt_password(self.password, pubkey)

            # 3. 提交登录
            login_res = self.session.post(
                f"{self.base_url}/login.do",
                data={
                    "username": self.username,
                    "password": encrypted_password,
                    "publickey": pubkey,
                    "fallbackUrl": "/newindex.do",
                    "rememberMe": "false",
                },
                timeout=10,
            )

            # 3. 检查登录结果（对齐原始实现）
            if "newindex.do" in str(login_res.url) or "menuconfig" in login_res.text.lower():
                self._logged_in = True
                return {"ok": True, "msg": "登录成功"}
            return {"ok": False, "error": "登录失败，请检查账号密码"}

        except requests.Timeout:
            return {"ok": False, "error": "连接超时，请检查服务器地址"}
        except requests.ConnectionError:
            return {"ok": False, "error": "无法连接服务器，请检查网络"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def _ensure_login(self) -> dict:
        """确保已登录"""
        if not self._logged_in:
            result = self.login()
            if not result["ok"]:
                return result
        return {"ok": True}

    def query(self, product: str = "", datatype: str = "0", limit: int = 50, page: int = 1) -> dict:
        """查询 TMS 数据（对齐原始实现）"""
        auth = self._ensure_login()
        if not auth["ok"]:
            return auth

        try:
            params = {"page": page, "limit": limit, "datatype": datatype}
            if product:
                params["search_CONTAIN_field12"] = product
                params["search_CONTAIN_name"] = product

            resp = self.session.get(
                f"{self.base_url}/core/analysis/paging.do",
                params=params,
                headers={"Accept": "application/json"},
                timeout=15,
            )

            if resp.status_code != 200:
                return {"ok": False, "error": f"HTTP {resp.status_code}"}

            data = resp.json()
            if not data:
                return {"ok": False, "error": "返回数据为空"}

            rows = data.get("data") or []
            total = data.get("totalRecords", 0)

            summary = []
            for row in rows:
                product_name = row.get("itemcode", "")
                if not product_name and "@" in (row.get("FTPFolder") or ""):
                    product_name = row["FTPFolder"].split("@")[1]

                summary.append({
                    "product": product_name,
                    "lot": row.get("lotid", ""),
                    "date": row.get("createdate", ""),
                    "program": row.get("program", ""),
                    "yield": row.get("yield", ""),
                    "pass": row.get("passcount", ""),
                    "fail": row.get("failcount", ""),
                    "tester": row.get("tester", ""),
                    "id": row.get("id", ""),
                    "dataSeq": row.get("dataSeq") or row.get("field15", "OTHER"),
                })

            return {"ok": True, "data": summary, "total": total}

        except Exception as e:
            return {"ok": False, "error": str(e)}

    def query_all(self, product: str = "", datatype: str = "0", max_pages: int = 10) -> dict:
        """查询 TMS 全部数据（自动翻页）"""
        auth = self._ensure_login()
        if not auth["ok"]:
            return auth

        all_rows = []
        page = 1
        page_size = 100

        try:
            while page <= max_pages:
                params = {"page": page, "limit": page_size, "datatype": datatype}
                if product:
                    params["search_CONTAIN_field12"] = product
                    params["search_CONTAIN_name"] = product

                resp = self.session.get(
                    f"{self.base_url}/core/analysis/paging.do",
                    params=params,
                    headers={"Accept": "application/json"},
                    timeout=15,
                )

                if resp.status_code != 200:
                    break

                data = resp.json()
                if not data:
                    break

                rows = data.get("data") or []
                total = data.get("totalRecords", 0)

                for row in rows:
                    product_name = row.get("itemcode", "")
                    if not product_name and "@" in (row.get("FTPFolder") or ""):
                        product_name = row["FTPFolder"].split("@")[1]

                    all_rows.append({
                        # 2026-10-28: 扩展字段，供 MCP 实时查询区分 FT/CP（factory/teststate）、
                        # 显示批次/晶圆（lot/wafer）与数量口径（total=quantity）
                        "product": product_name,
                        "name": row.get("name", ""),
                        "field12": row.get("field12", "") or row.get("program", ""),
                        "factory": row.get("factory", "") or row.get("field18", ""),
                        "teststate": row.get("teststate", "") or row.get("field10", ""),
                        "lot": row.get("lotid", ""),
                        "wafer": row.get("waferid", ""),
                        "station": row.get("station", ""),
                        "date": row.get("createdate", ""),
                        "edate": row.get("edate", ""),
                        "program": row.get("program", ""),
                        "yield": row.get("yield", ""),
                        "pass": row.get("passcount", ""),
                        "fail": row.get("failcount", ""),
                        "total": row.get("quantity", "") or row.get("field1", ""),
                        "tester": row.get("tester", ""),
                        "id": row.get("id", ""),
                        "dataSeq": row.get("dataSeq") or row.get("field15", "OTHER"),
                    })

                # 如果已经获取全部数据，停止翻页
                if len(all_rows) >= total or len(rows) < page_size:
                    break

                page += 1

            return {"ok": True, "data": all_rows, "total": len(all_rows)}

        except Exception as e:
            return {"ok": False, "error": str(e)}

    def analyze(self, chip: str, datatype: str = "0") -> dict:
        """分析芯片数据"""
        auth = self._ensure_login()
        if not auth["ok"]:
            return auth

        try:
            # 1. 按程序名搜索
            resp = self.session.get(
                f"{self.base_url}/core/analysis/paging.do",
                params={
                    "page": "1", "limit": "100", "datatype": datatype,
                    "search_CONTAIN_field12": chip,
                },
                headers={"Accept": "application/json"},
                timeout=15,
            )
            data = resp.json()
            rows = data.get("data") or []

            # 2. 如果没结果，按文件名搜索
            if not rows:
                resp = self.session.get(
                    f"{self.base_url}/core/analysis/paging.do",
                    params={
                        "page": "1", "limit": "100", "datatype": datatype,
                        "search_CONTAIN_name": chip,
                    },
                    headers={"Accept": "application/json"},
                    timeout=15,
                )
                data = resp.json()
                rows = data.get("data") or []

            if not rows:
                return {"ok": False, "error": f"未找到 {chip} 的数据"}

            # 3. 多字段校验匹配
            matched = []
            for row in rows:
                check_fields = [
                    row.get("itemcode", ""),
                    row.get("FTPFolder", ""),
                    row.get("program", ""),
                    row.get("lotid", ""),
                    row.get("name", ""),
                ]
                if any(chip.upper() in f.upper() for f in check_fields if f):
                    matched.append(row)

            if not matched:
                return {"ok": False, "error": f"未找到 {chip} 的匹配数据"}

            # 4. 按测试类型分组
            groups = {}
            for row in matched:
                seq = row.get("dataSeq") or row.get("field15", "OTHER")
                groups.setdefault(seq, []).append(row)

            # 5. 生成报告
            from datetime import datetime
            seq_names = {
                "FT": "量产测试", "FT1": "第一次FT", "RT1": "第一次复测",
                "RT2": "第二次复测", "QA": "质量分析", "OTHER": "其他",
            }

            report = f"## {chip} Winner Solution 数据分析报告\n\n"
            report += f"**数据源**: Winner Solution ({self.base_url})\n"
            report += f"**查询时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            report += f"**总记录**: {len(matched)} 条\n"
            report += f"**测试类型**: {', '.join(sorted(groups.keys()))}\n\n"

            for seq in sorted(groups.keys()):
                g = groups[seq]
                seq_name = seq_names.get(seq, seq)
                report += f"\n### {seq_name} ({seq}) — {len(g)} 条\n\n"

                # 修复：安全转换 yield 为 float
                yields = []
                for r in g:
                    y = r.get("yield")
                    if y is not None and y != "":
                        try:
                            val = float(y)
                            if val > 0:
                                yields.append(val)
                        except (ValueError, TypeError):
                            pass
                
                lots = list(set(r.get("lotid", "") for r in g if r.get("lotid")))
                progs = list(set(r.get("program", "") for r in g if r.get("program")))

                if yields:
                    avg_yield = sum(yields) / len(yields)
                    report += f"| 指标 | 值 |\n|------|-----|\n"
                    report += f"| 平均Yield | {avg_yield:.2f}% |\n"
                    report += f"| 最低Yield | {min(yields):.2f}% |\n"
                    report += f"| 最高Yield | {max(yields):.2f}% |\n"

                report += f"| 批次 | {', '.join(lots[:3])} |\n" if lots else ""
                report += f"| 程序 | {', '.join(progs[:3])} |\n" if progs else ""
                report += "\n| 批次 | 程序 | Yield | Pass | Fail | 日期 |\n"
                report += "|------|------|-------|------|------|------|\n"
                for row in g[:10]:
                    report += f"| {row.get('lotid','')} | {row.get('program','')} | {row.get('yield','')}% | {row.get('passcount','')} | {row.get('failcount','')} | {(row.get('createdate','') or '')[:10]} |\n"

            return {
                "ok": True, "report": report, "total": len(matched),
                "groups": sorted(groups.keys()),
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def download(self, id: str, datatype: str = "0") -> dict:
        """下载 TMS 数据 CSV"""
        auth = self._ensure_login()
        if not auth["ok"]:
            return auth

        try:
            resp = self.session.post(
                f"{self.base_url}/core/analysis/download.do",
                data={"id": id, "datatype": datatype, "type": "1"},
                timeout=15,
            )

            if resp.status_code != 200:
                return {"ok": False, "error": f"下载失败: HTTP {resp.status_code}"}

            csv_text = resp.text

            # 解析元数据
            meta = {}
            for line in csv_text.split("\n"):
                line = line.strip()
                if line.startswith("[") and "]," in line:
                    parts = line.split("],", 1)
                    key = parts[0].replace("[", "").replace("]", "").strip()
                    val = parts[1].strip() if len(parts) > 1 else ""
                    meta[key] = val

            # 解析 Bin 分布
            bins = []
            for line in csv_text.split("\n"):
                if line.startswith("SBin["):
                    parts = line.strip().split(",")
                    if len(parts) >= 4:
                        bins.append({
                            "bin": parts[0].replace("SBin[", "").replace("]", "").strip(),
                            "name": parts[1].strip(),
                            "count": parts[2].strip(),
                            "pct": parts[3].strip(),
                        })

            return {"ok": True, "csvData": csv_text, "meta": meta, "bins": bins}
        except Exception as e:
            return {"ok": False, "error": str(e)}
