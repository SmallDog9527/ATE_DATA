"""
OSAT FTP 客户端模块 — 管理所有测试厂的 FTP/SFTP 连接
支持连接测试、目录浏览、文件搜索、数据导出
"""

import threading
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from ftplib import FTP
from dataclasses import dataclass, field
from typing import Optional

import paramiko
from runtime_config import DATA_DIR


# ============ 配置 ============
CONFIG_FILE = os.environ.get("CHIP_FTP_CONFIG", str(DATA_DIR / "ftp_config.json"))

# 默认 FTP 配置
DEFAULT_FACTORIES = [
    {"name": "JCAP", "host": "218.90.131.142", "port": 21, "user": "JCAPHL", "pwd": "SCT123456", "path": "/test/JCAP/HL", "type": "ftp", "status": "unknown"},
    {"name": "HTKS", "host": "ftp.htkjxa.com", "port": 50861, "user": "ht_ksAA36", "pwd": "8npQ5ybn", "path": "/", "type": "sftp", "status": "unknown"},
    {"name": "Carsem", "host": "218.90.131.142", "port": 26, "user": "hlcarsem", "pwd": "1234567890", "path": "/data", "type": "ftp", "status": "unknown"},
    {"name": "Chipmore", "host": "58.240.168.188", "port": 21, "user": "ctm20045", "pwd": "S9Ic54sN", "path": "/Datalog", "type": "ftp", "status": "unknown"},
    {"name": "LBS", "host": "211.198.50.60", "port": 21, "user": "halomicro", "pwd": "zJ7860lP", "path": "/TESTDATA", "type": "ftp", "status": "unknown"},
    {"name": "UCD", "host": "222.209.208.99", "port": 21, "user": "HMC", "pwd": "HMC$66v5", "path": "/FT_DATA", "type": "ftp", "status": "unknown"},
    {"name": "V-TEST", "host": "180.169.75.10", "port": 21123, "user": "AXD", "pwd": "6oCjRysQ!48Q#s!", "path": "/TestData", "type": "ftp", "status": "unknown"},
    {"name": "GTK", "host": "47.112.110.202", "port": 21, "user": "GTK", "pwd": "Chaofeng-2021", "path": "/Test_Data_GTK", "type": "ftp", "status": "unknown"},
    {"name": "CMC", "host": "47.112.110.202", "port": 21, "user": "CMC", "pwd": "CMC@2023", "path": "/CMC/DATALOG", "type": "ftp", "status": "unknown"},
    {"name": "CMC-1", "host": "ftp.cmc-ic.cn", "port": 21, "user": "CFTP-04", "pwd": "P8f#457c", "path": "/CMC", "type": "ftp", "status": "unknown"},
    {"name": "HTJS", "host": "218.206.107.55", "port": 21, "user": "AA36", "pwd": "3dUTNRgp", "path": "/Datalog", "type": "ftp", "status": "unknown"},
    {"name": "TFME", "host": "sft.ftme.com", "port": 21, "user": "AO3MAP", "pwd": "M4dm336C", "path": "/", "type": "ftp", "status": "unknown"},
    {"name": "HTKS_SH", "host": "192.168.1.15", "port": 21, "user": "htksuser", "pwd": "Htksext2026", "path": "/Datalog-HTKS", "type": "ftp", "status": "unknown"},
    {"name": "Chipmore_SH", "host": "192.168.1.15", "port": 21, "user": "cmuser", "pwd": "chipmore@2026", "path": "/Datalog-CM", "type": "ftp", "status": "unknown"},
]


@dataclass
class FTPConfig:
    name: str
    host: str
    port: int
    user: str
    pwd: str
    path: str
    type: str = "ftp"  # ftp or sftp
    status: str = "unknown"
    error: str = ""
    file_count: int = 0
    dir_count: int = 0


class OSATFTPClient:
    """OSAT FTP 客户端管理器"""

    def __init__(self):
        self.factories = self._load_config()
        self._connections = {}
        self._lock = threading.Lock()

    def _load_config(self) -> list:
        """加载配置"""
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                return [FTPConfig(**item) for item in data]
            except Exception:
                pass
        return [FTPConfig(**item) for item in DEFAULT_FACTORIES]

    def save_config(self):
        """保存配置"""
        data = [{"name": f.name, "host": f.host, "port": f.port, "user": f.user,
                 "pwd": f.pwd, "path": f.path, "type": f.type, "status": f.status,
                 "error": f.error, "file_count": f.file_count, "dir_count": f.dir_count}
                for f in self.factories]
        os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def update_factory(self, name: str, **kwargs):
        """更新工厂配置"""
        for f in self.factories:
            if f.name == name:
                for k, v in kwargs.items():
                    if hasattr(f, k):
                        setattr(f, k, v)
                break
        self.save_config()

    def get_connection(self, factory: FTPConfig):
        """获取或创建连接"""
        key = f"{factory.name}:{factory.host}:{factory.port}"

        with self._lock:
            if key in self._connections:
                return self._connections[key]

        # 创建新连接
        if factory.type == "sftp":
            conn = self._connect_sftp(factory)
        else:
            conn = self._connect_ftp(factory)

        with self._lock:
            self._connections[key] = conn

        return conn

    def _connect_ftp(self, factory: FTPConfig):
        """FTP 连接"""
        ftp = FTP()
        ftp.connect(factory.host, factory.port, timeout=30)
        ftp.login(factory.user, factory.pwd)
        return ftp

    def _connect_sftp(self, factory: FTPConfig):
        """SFTP 连接"""
        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        ssh.connect(factory.host, port=factory.port, username=factory.user,
                    password=factory.pwd, timeout=60, look_for_keys=False, allow_agent=False)
        return ssh

    def close_all(self):
        """关闭所有连接"""
        with self._lock:
            for key, conn in self._connections.items():
                try:
                    if hasattr(conn, 'quit'):
                        conn.quit()
                    elif hasattr(conn, 'close'):
                        conn.close()
                except Exception:
                    pass
            self._connections.clear()

    def _ftp_conn(self, factory: FTPConfig):
        """获取池化 FTP 连接（NOOP 保活，失效自动重建）。
        背景：UCD 等服务器对高频新建连接敏感，连续多次快速重连会被临时拉黑
        （2026-10-28 实测 222.209.208.99 TCP 连接超时）；列举改走池后单连接复用。"""
        key = f"{factory.name}:{factory.host}:{factory.port}"
        with self._lock:
            conn = self._connections.get(key)
        if conn is not None:
            try:
                conn.voidcmd("NOOP")
                return conn
            except Exception:
                with self._lock:
                    self._connections.pop(key, None)
                try:
                    conn.quit()
                except Exception:
                    pass
        conn = self._connect_ftp(factory)
        with self._lock:
            self._connections[key] = conn
        return conn

    def test_connection(self, factory: FTPConfig) -> dict:
        """测试单个工厂连接"""
        result = {"name": factory.name, "ok": False, "error": "", "files": 0, "dirs": 0}

        try:
            if factory.type == "sftp":
                # SFTP 测试
                ssh = paramiko.SSHClient()
                ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                ssh.connect(factory.host, port=factory.port, username=factory.user,
                            password=factory.pwd, timeout=30, look_for_keys=False, allow_agent=False)
                sftp = ssh.open_sftp()

                files = sftp.listdir(factory.path if factory.path != "/" else "/")
                file_count = 0
                dir_count = 0
                for f in files:
                    try:
                        attr = sftp.stat(f"{factory.path}/{f}" if factory.path != "/" else f"/{f}")
                        if attr.st_mode & 0o40000 == 0o40000:
                            dir_count += 1
                        else:
                            file_count += 1
                    except Exception:
                        dir_count += 1

                sftp.close()
                ssh.close()
                result["ok"] = True
                result["files"] = file_count
                result["dirs"] = dir_count

            else:
                # FTP 测试
                ftp = FTP()
                ftp.connect(factory.host, factory.port, timeout=30)
                ftp.login(factory.user, factory.pwd)

                if factory.path != "/":
                    ftp.cwd(factory.path)

                items = []
                ftp.retrlines('LIST', items.append)

                file_count = 0
                dir_count = 0
                for item in items:
                    if item.startswith('d'):
                        dir_count += 1
                    else:
                        file_count += 1

                ftp.quit()
                result["ok"] = True
                result["files"] = file_count
                result["dirs"] = dir_count

        except Exception as e:
            result["error"] = str(e)

        # 更新状态
        self.update_factory(factory.name,
                           status="connected" if result["ok"] else "error",
                           error=result["error"],
                           file_count=result["files"],
                           dir_count=result["dirs"])

        return result

    def test_all_connections(self, callback=None) -> list:
        """测试所有工厂连接"""
        results = []

        def test_one(factory):
            r = self.test_connection(factory)
            if callback:
                callback(r)
            return r

        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {executor.submit(test_one, f): f for f in self.factories}
            for future in as_completed(futures):
                results.append(future.result())

        self.save_config()
        return results

    def list_products(self, factory: FTPConfig) -> list:
        """列出某厂的所有产品目录（失败/空结果自动重试一次，抗外网抖动）"""
        result = self._list_products_once(factory)
        if result:
            return result
        return self._list_products_once(factory)

    def _list_products_once(self, factory: FTPConfig) -> list:
        products = []
        try:
            if factory.type == "sftp":
                ssh = paramiko.SSHClient()
                ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                ssh.connect(factory.host, port=factory.port, username=factory.user,
                            password=factory.pwd, timeout=30, look_for_keys=False, allow_agent=False)
                sftp = ssh.open_sftp()
                path = factory.path if factory.path != "/" else "/"
                files = sftp.listdir(path)
                for f in sorted(files):
                    try:
                        attr = sftp.stat(f"{path}/{f}")
                        if attr.st_mode & 0o40000 == 0o40000:
                            products.append(f)
                    except Exception:
                        pass
                sftp.close()
                ssh.close()
            else:
                ftp = self._ftp_conn(factory)
                if factory.path != "/":
                    ftp.cwd(factory.path)
                items = []
                ftp.retrlines('LIST', items.append)
                for item in items:
                    # 兼容 Unix(-rw/d 开头) 与 Windows(<DIR>) 两种 LIST 格式
                    if item.startswith('d') or '<DIR>' in item.upper():
                        products.append(item.split()[-1])
                # 池化连接不 quit，留给后续调用复用
        except Exception:
            pass
        return products

    def list_files(self, factory: FTPConfig, product_path: str = "") -> list:
        """列出某产品目录的所有文件（失败/空结果自动重试一次，抗外网抖动）"""
        result = self._list_files_once(factory, product_path)
        if result:
            return result
        return self._list_files_once(factory, product_path)

    def _list_files_once(self, factory: FTPConfig, product_path: str = "") -> list:
        files = []
        try:
            if factory.type == "sftp":
                ssh = paramiko.SSHClient()
                ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                ssh.connect(factory.host, port=factory.port, username=factory.user,
                            password=factory.pwd, timeout=30, look_for_keys=False, allow_agent=False)
                sftp = ssh.open_sftp()
                base = factory.path if factory.path != "/" else "/"
                full_path = f"{base}/{product_path}" if product_path else base
                items = sftp.listdir(full_path)
                for f in sorted(items):
                    try:
                        attr = sftp.stat(f"{full_path}/{f}")
                        is_dir = attr.st_mode & 0o40000 == 0o40000
                        size = attr.st_size if not is_dir else 0
                        files.append({"name": f, "is_dir": is_dir, "size": size})
                    except Exception:
                        files.append({"name": f, "is_dir": True, "size": 0})
                sftp.close()
                ssh.close()
            else:
                ftp = self._ftp_conn(factory)
                base = factory.path if factory.path != "/" else "/"
                full_path = f"{base}/{product_path}" if product_path else base
                ftp.cwd(full_path)
                items = []
                ftp.retrlines('LIST', items.append)
                for item in items:
                    parts = item.split()
                    name = parts[-1]
                    # 兼容两种 LIST 格式；size 列位置不定，解析失败置 0（曾因
                    # int(parts[4]) 抛异常把整次列举吞成空列表，UCD /CP_DATA 即中招）
                    is_dir = item.startswith('d') or '<DIR>' in item.upper()
                    size = 0
                    if not is_dir:
                        try:
                            size = int(parts[4])
                        except (ValueError, IndexError):
                            size = 0
                    files.append({"name": name, "is_dir": is_dir, "size": size})
                # 池化连接不 quit，留给后续调用复用
        except Exception:
            pass
        return files

    def download_file(self, factory: FTPConfig, remote_path: str, local_path: str) -> bool:
        """下载文件（复用连接优化版）"""
        try:
            if factory.type == "sftp":
                # SFTP 每次新建连接（paramiko 不支持多线程共享连接）
                ssh = paramiko.SSHClient()
                ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
                ssh.connect(factory.host, port=factory.port, username=factory.user,
                            password=factory.pwd, timeout=30, look_for_keys=False, allow_agent=False)
                sftp = ssh.open_sftp()
                sftp.get(remote_path, local_path)
                sftp.close()
                ssh.close()
            else:
                # FTP 使用连接池或新建连接
                key = f"{factory.name}:{factory.host}:{factory.port}"
                
                # 尝试从连接池获取
                with self._lock:
                    if key in self._connections:
                        ftp = self._connections[key]
                        try:
                            ftp.voidcmd("NOOP")  # 测试连接是否有效
                        except Exception:
                            # 连接已失效，重新创建
                            ftp = self._connect_ftp(factory)
                            self._connections[key] = ftp
                    else:
                        ftp = self._connect_ftp(factory)
                        self._connections[key] = ftp
                
                # 下载文件
                with open(local_path, 'wb') as f:
                    ftp.retrbinary(f'RETR {remote_path}', f.write)
            
            return True
        except Exception as e:
            print(f"[ERROR] 下载失败 {remote_path}: {e}")
            # 连接可能出错，移除缓存
            with self._lock:
                key = f"{factory.name}:{factory.host}:{factory.port}"
                if key in self._connections:
                    del self._connections[key]
            return False

    def export_all_data(self, factory: FTPConfig, local_dir: str, progress_callback=None) -> dict:
        """导出某厂的所有数据"""
        result = {"ok": False, "total_files": 0, "downloaded": 0, "errors": []}

        try:
            os.makedirs(local_dir, exist_ok=True)
            products = self.list_products(factory)
            result["total_files"] = len(products)

            for i, product in enumerate(products):
                if progress_callback:
                    progress_callback(i + 1, len(products), product)

                files = self.list_files(factory, product)
                for file_info in files:
                    if not file_info["is_dir"]:
                        remote = f"{factory.path}/{product}/{file_info['name']}"
                        local = os.path.join(local_dir, factory.name, product, file_info["name"])
                        os.makedirs(os.path.dirname(local), exist_ok=True)
                        if self.download_file(factory, remote, local):
                            result["downloaded"] += 1
                        else:
                            result["errors"].append(remote)

            result["ok"] = True
        except Exception as e:
            result["errors"].append(str(e))

        return result


# ============ 单例 ============
ftp_client = OSATFTPClient()
