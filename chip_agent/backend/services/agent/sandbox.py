# -*- coding: utf-8 -*-
"""
ChipAgent 沙盒系统

安全模型：
- 公司 AI 环境（api_url 主机 ∈ trusted_ai_hosts）→ 信任模式，可访问任意文件夹
- 非公司 AI 环境（外部 API）→ 强制沙盒，只能访问 sandbox_dir 内路径

沙盒执行的防护（由强到弱，当前非管理员 Windows 环境尽量用足）：
1. Job Object   —— 限制 CPU/内存/进程数，防"跑飞"、防 fork 炸弹（无需管理员）
2. Restricted Token —— 去掉管理员/系统权限，防系统级操作（非管理员下只能去掉自身权限）
3. 路径守卫注入  —— 在 run_python 代码开头注入 open/glob/os.* 等文件操作的沙盒包装，
                    越界路径抛 PermissionError（这是当前非管理员环境真正挡住"访问用户其他文件夹"的手段）
4. 命令路径检查  —— run_command 里出现的越界路径被拦截

注意：非管理员下无法用目录 ACL 真正锁死"当前用户自己的文件"（ACL 允许自己完全访问）。
这是 Windows + 非管理员的固有限制，若未来以管理员/服务运行，可再加目录 ACL 做到绝对锁死。
"""
import os
import re
import sys
import json
import tempfile
import subprocess
import urllib.parse

# ─── 路径工具 ───────────────────────────────────────────────────────────────

def _norm(path):
    """规范化路径（大小写不敏感比较用）。"""
    try:
        return os.path.normcase(os.path.realpath(os.path.abspath(path)))
    except Exception:
        return os.path.normcase(os.path.abspath(path))


def path_is_within(path, root):
    """判断 path 是否在 root 目录内（含 root 本身）。"""
    try:
        p = _norm(path)
        r = _norm(root)
        if p == r:
            return True
        return p.startswith(r + os.sep)
    except Exception:
        return False


def _extract_uripath(s):
    """从 file:// 或带盘符的字符串提取路径。"""
    s = s.strip().strip("'\"")
    if s.startswith("file://"):
        s = s[len("file://"):]
    return s


# ─── 敏感路径判定（供"读文档 / 读源码 / 识图 / 解析网表"共用）──────────────
# 这些位置的用途是"处理用户文档"，不是"读取应用自身的秘密"。
# 在此统一拦截，避免凭据文件被当作普通文档读走、再经模型回答外发。
_SENSITIVE_NAMES = frozenset({
    '.credentials.yaml', 'halo_key.tmp', 'ftp_config.json',
    '.env', '.netrc', '_netrc', 'id_rsa', 'id_dsa', 'id_ecdsa', 'id_ed25519',
    'known_hosts', '.git-credentials',
})
_SENSITIVE_DIRS = frozenset({'.ssh', '.aws', '.gnupg', '.azure', '.kube'})
_SENSITIVE_EXTS = frozenset({'.key', '.pem', '.pfx', '.p12', '.keystore', '.jks'})


def is_sensitive_path(path) -> bool:
    """路径是否指向凭据/密钥类文件（命中则拒绝读取）。"""
    try:
        p = os.path.normcase(os.path.abspath(str(path)))
    except Exception:
        return True  # 无法判定 → 按敏感处理，保守拒绝
    parts = p.replace('\\', '/').split('/')
    if any(seg.lower() in _SENSITIVE_DIRS for seg in parts):
        return True
    name = parts[-1] if parts else ''
    if name in _SENSITIVE_NAMES:
        return True
    ext = os.path.splitext(name)[1]
    return ext in _SENSITIVE_EXTS


# ─── 环境判定 ──────────────────────────────────────────────────────────────

def is_trusted_ai(api_url, trusted_hosts=None):
    """判断当前 AI 是否公司（信任）环境。

    api_url: 当前配置的 AI 接口 URL
    trusted_hosts: 信任主机列表（如 ['aistudio.halomicro.com']）
    """
    if not api_url:
        return False
    trusted_hosts = trusted_hosts or []
    try:
        host = urllib.parse.urlparse(api_url).hostname or ""
        host = host.lower()
    except Exception:
        host = str(api_url).lower()
    for t in trusted_hosts:
        t = (t or "").lower().strip()
        if not t:
            continue
        # 支持精确主机或域后缀匹配（halomicro.com 匹配 aistudio.halomicro.com）
        if host == t or host.endswith("." + t):
            return True
    return False


# ─── 沙盒路径守卫（run_python 代码注入用） ─────────────────────────────────

def _guard_prelude(sandbox_dir):
    """生成注入到 run_python 代码开头的沙盒守卫代码。

    包装 open / glob / os.listdir / os.walk / os.remove / os.rename / shutil 等
    文件操作，越界路径抛 PermissionError。cwd 固定到 sandbox_dir。
    """
    sb = repr(os.path.normcase(os.path.realpath(sandbox_dir)))
    # repr 给出带引号的合法 Python 字面量，中文保留，反斜杠转义正确
    return f'''# ==== 沙盒守卫（自动注入，越界访问被拦截） ====
import os as _sb_os, builtins
_sb_ROOT = {sb}
_sb_ROOT = _sb_os.path.normcase(_sb_os.path.realpath(_sb_ROOT))
_sb_os.chdir(_sb_ROOT)
def _sb_in(p):
    try:
        _p = _sb_os.path.normcase(_sb_os.path.realpath(_sb_os.path.abspath(p)))
        return _p == _sb_ROOT or _p.startswith(_sb_ROOT + _sb_os.sep)
    except Exception:
        return False
_sb_real_open = builtins.open            # 原始 open
_sb_real_listdir = _sb_os.listdir        # 原始 os.listdir
_sb_real_walk = _sb_os.walk              # 原始 os.walk
_sb_real_remove = _sb_os.remove          # 原始 os.remove
_sb_real_rename = _sb_os.rename          # 原始 os.rename
_sb_real_rmdir = _sb_os.rmdir            # 原始 os.rmdir
_sb_real_unlink = _sb_os.unlink          # 原始 os.unlink
_sb_real_mkdir = _sb_os.mkdir            # 原始 os.mkdir
_sb_real_makedirs = _sb_os.makedirs      # 原始 os.makedirs
_sb_real_stat = _sb_os.stat              # 原始 os.stat
_sb_real_exists = _sb_os.path.exists     # 原始 os.path.exists
_sb_real_getsize = _sb_os.path.getsize   # 原始 os.path.getsize
_sb_real_glob = None                     # glob 用局部 import
def _sb_open(p, *a, **k):
    if not _sb_in(p):
        raise PermissionError(f"沙盒拦截：禁止访问 {{p}}（只能在沙盒目录内操作）")
    return _sb_real_open(p, *a, **k)
builtins.open = _sb_open
def _sb_glob(p, *a, **k):
    import glob as _g
    if not _sb_in(p):
        raise PermissionError(f"沙盒拦截：禁止访问 {{p}}")
    return _g.glob(p, *a, **k)
def _sb_listdir(p="."):
    _p = _sb_os.path.join(_sb_ROOT, p) if not _sb_os.path.isabs(p) else p
    if not _sb_in(_p):
        raise PermissionError(f"沙盒拦截：禁止访问 {{p}}")
    return _sb_real_listdir(_p)
def _sb_walk(p, *a, **k):
    if not _sb_in(p):
        raise PermissionError(f"沙盒拦截：禁止访问 {{p}}")
    return _sb_real_walk(p, *a, **k)
def _sb_remove(p):
    if not _sb_in(p):
        raise PermissionError(f"沙盒拦截：禁止访问 {{p}}")
    return _sb_real_remove(p)
def _sb_rename(s, d):
    if not _sb_in(s) or not _sb_in(d):
        raise PermissionError(f"沙盒拦截：禁止访问 {{s}} -> {{d}}")
    return _sb_real_rename(s, d)
def _sb_rmdir(p):
    if not _sb_in(p):
        raise PermissionError(f"沙盒拦截：禁止访问 {{p}}")
    return _sb_real_rmdir(p)
def _sb_unlink(p):
    if not _sb_in(p):
        raise PermissionError(f"沙盒拦截：禁止访问 {{p}}")
    return _sb_real_unlink(p)
def _sb_mkdir(p, *a, **k):
    if not _sb_in(p):
        raise PermissionError(f"沙盒拦截：禁止访问 {{p}}")
    return _sb_real_mkdir(p, *a, **k)
def _sb_makedirs(p, *a, **k):
    if not _sb_in(p):
        raise PermissionError(f"沙盒拦截：禁止访问 {{p}}")
    return _sb_real_makedirs(p, *a, **k)
def _sb_stat(p, *a, **k):
    if not _sb_in(p):
        raise PermissionError(f"沙盒拦截：禁止访问 {{p}}")
    return _sb_real_stat(p, *a, **k)
def _sb_exists(p):
    if not _sb_in(p):
        raise PermissionError(f"沙盒拦截：禁止访问 {{p}}")
    return _sb_real_exists(p)
def _sb_getsize(p):
    if not _sb_in(p):
        raise PermissionError(f"沙盒拦截：禁止访问 {{p}}")
    return _sb_real_getsize(p)
def _sb_join(*parts):
    return _sb_os.path.join(*parts)
# 打补丁：os / os.path / shutil / glob / builtins
_sb_os.listdir = _sb_listdir
_sb_os.walk = _sb_walk
_sb_os.remove = _sb_remove
_sb_os.rename = _sb_rename
_sb_os.rmdir = _sb_rmdir
_sb_os.unlink = _sb_unlink
_sb_os.mkdir = _sb_mkdir
_sb_os.makedirs = _sb_makedirs
_sb_os.stat = _sb_stat
_sb_os.path.exists = _sb_exists
_sb_os.path.getsize = _sb_getsize
import glob as _sb_globm
_sb_globm.glob = _sb_glob
import shutil as _sb_shutil
def _sb_reject(s, d=None):
    _t = f"{{s}}" + (f" -> {{d}}" if d else "")
    raise PermissionError(f"沙盒拦截: {{_t}}")
def _sb_copy(s, d):
    if not (_sb_in(s) and _sb_in(d)):
        _sb_reject(s, d)
    import shutil as _m
    return _m.copy(s, d)
_sb_shutil.copy = _sb_copy
_sb_shutil.copy2 = _sb_copy
_sb_shutil.copyfile = _sb_copy
_sb_shutil.move = _sb_copy
if hasattr(_sb_shutil, "rmtree"):
    _sb_real_rmtree = _sb_shutil.rmtree   # 保存原始 rmtree
    def _sb_rmtree(p, *a, **k):
        if not _sb_in(p):
            _sb_reject(p)
        return _sb_real_rmtree(p, *a, **k)
    _sb_shutil.rmtree = _sb_rmtree
# ── 危险模块 / 进程调用拦截 ──
# 进程内 monkeypatch 无法构成真正的安全边界（见模块 docstring），
# 但至少堵住"一行 import subprocess 就绕过全部路径限制"这条最短逃逸路径。
_sb_BLOCKED = ('subprocess', 'ctypes', 'multiprocessing', 'pty', 'winreg',
               'msvcrt', 'fcntl', 'pdb')
_sb_real_import = builtins.__import__
def _sb_import(name, *a, **k):
    if name.split('.')[0] in _sb_BLOCKED:
        raise PermissionError(
            f"沙盒拦截：沙盒模式下禁止使用 {{name}} 模块。"
            "如需执行命令/系统调用，请让用户在「设置 → 文件访问」切换到「任意访问」模式。")
    return _sb_real_import(name, *a, **k)
builtins.__import__ = _sb_import
def _sb_blocked_call(*a, **k):
    raise PermissionError("沙盒拦截：沙盒模式下禁止进程/命令类系统调用")
for _sb_name in ('system', 'popen', 'execv', 'execve', 'execvp', 'execvpe',
                 'spawnv', 'spawnve', 'spawnl', 'spawnle', 'fork', 'startfile'):
    if hasattr(_sb_os, _sb_name):
        setattr(_sb_os, _sb_name, _sb_blocked_call)
# ==== 沙盒守卫结束 ====
'''


def _sandbox_command_guard(cmd, sandbox_dir):
    """检查 run_command 命令里是否含越界路径。返回 (ok, reason)。"""
    # 简单启发式：检查常见的绝对路径 / 盘符路径 / 主目录引用
    sb = _norm(sandbox_dir)
    # 当前用户目录（沙盒外敏感）
    home = _norm(os.path.expanduser("~"))
    proj_root = _norm(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

    # 找命令里的绝对路径
    paths = re.findall(r'[A-Za-z]:\\\\[^\s;|&<>"\']+|[A-Za-z]:/[^\s;|&<>"\']+|\\\\[^\\s]+', cmd)
    for p in paths:
        p2 = _extract_uripath(p)
        try:
            norm = _norm(p2)
        except Exception:
            continue
        # 越界：不在沙盒内，且是存在的绝对路径
        if not path_is_within(norm, sb):
            # 排除只读系统工具路径（如 C:\Windows、python.exe、C:\Program Files）
            low = norm.lower()
            if low.startswith("c:\\windows") or low.startswith("c:\\program") or low.startswith("c:\\python") or low.startswith("c:\\users\\" + os.environ.get("USERNAME", "").lower() + "\\appdata") or low.endswith(".exe"):
                continue
            return False, f"命令包含沙盒外路径: {p2}"
    return True, ""


# ─── 沙盒执行器 ────────────────────────────────────────────────────────────

class Sandbox:
    """沙盒执行器。封装受限子进程执行。

    用法：
        sb = Sandbox(sandbox_dir, limits)
        # run_python:
        sb.run_python(code, timeout, cwd)
        # run_command:
        sb.run_command(cmd, timeout, cwd, encoding)
    """

    def __init__(self, sandbox_dir, limits=None):
        self.sandbox_dir = sandbox_dir or os.path.join(tempfile.gettempdir(), "chipagent_sandbox")
        os.makedirs(self.sandbox_dir, exist_ok=True)
        self.limits = limits or {}

    # ── Job Object（防跑飞）──
    def _apply_job_object(self):
        """创建 Job Object 限制子进程 CPU/内存/进程数。失败返回 None（不阻塞）。"""
        try:
            import win32job
            import win32api
            import win32con
            job = win32job.CreateJobObject(None, "")
            info = win32job.QueryInformationJobObject(
                job, win32job.JobObjectExtendedLimitInformation)
            # CPU 时间上限
            cpu_s = int(self.limits.get("max_cpu_seconds", 30))
            info['BasicLimitInformation']['PerProcessUserTimeLimit'] = cpu_s * 10000000  # 100ns units
            info['BasicLimitInformation']['LimitFlags'] = info['BasicLimitInformation']['LimitFlags'] | win32job.JOB_OBJECT_LIMIT_PROCESS_TIME
            # 内存上限
            mem_mb = int(self.limits.get("max_memory_mb", 512))
            info['ProcessMemoryLimit'] = mem_mb * 1024 * 1024
            info['JobMemoryLimit'] = mem_mb * 1024 * 1024
            info['BasicLimitInformation']['LimitFlags'] = info['BasicLimitInformation']['LimitFlags'] | win32job.JOB_OBJECT_LIMIT_PROCESS_MEMORY | win32job.JOB_OBJECT_LIMIT_JOB_MEMORY
            # 进程数上限
            nproc = int(self.limits.get("max_processes", 4))
            info['BasicLimitInformation']['ActiveProcessLimit'] = nproc
            info['BasicLimitInformation']['LimitFlags'] = info['BasicLimitInformation']['LimitFlags'] | win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, info)
            return job
        except Exception:
            return None

    def _assign_to_job(self, job, proc_handle):
        """把子进程挂到 job。失败不阻塞。"""
        if job is None:
            return
        try:
            import win32job
            win32job.AssignProcessToJobObject(job, proc_handle)
        except Exception:
            pass

    # ── Restricted Token（去管理员权限）──
    def _get_restricted_token(self):
        """创建去掉管理员/系统权限的受限 token。失败返回 None（不阻塞）。"""
        try:
            import win32security
            import win32api
            hproc = win32api.GetCurrentProcess()
            htok = win32security.OpenProcessToken(hproc, win32security.TOKEN_ALL_ACCESS)
            return win32security.CreateRestrictedToken(
                htok, win32security.DISABLE_MAX_PRIVILEGE, None, None, None)
        except Exception:
            return None

    # ── run_python（沙盒）──
    def run_python(self, code, timeout=60, cwd=None):
        """沙盒模式执行 Python 代码：注入路径守卫 + Job Object。

        路径守卫（_guard_prelude）是当前非管理员环境真正挡文件访问的手段：
        把 open/glob/os.*/shutil 等文件操作包装成只能访问沙盒目录，越界抛 PermissionError。
        Job Object 防"跑飞"（CPU/内存/进程数上限）。
        """
        code = (code or "").strip()
        if not code:
            return {"error": "代码为空"}, False
        workdir = cwd or self.sandbox_dir
        os.makedirs(workdir, exist_ok=True)
        # 注入沙盒守卫
        guarded = _guard_prelude(self.sandbox_dir) + "\n" + code
        tmp_py = os.path.join(workdir, "_run_py_tmp.py")
        job = None
        try:
            with open(tmp_py, "w", encoding="utf-8") as f:
                f.write(guarded)
            job = self._apply_job_object()
            proc = subprocess.Popen(
                [sys.executable, tmp_py], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                encoding="utf-8", errors="replace", cwd=workdir)
            if job is not None and proc.pid:
                try:
                    import win32api
                    import win32con
                    _proc_handle = win32api.OpenProcess(win32con.PROCESS_ALL_ACCESS, False, proc.pid)
                    self._assign_to_job(job, _proc_handle)
                    win32api.CloseHandle(_proc_handle)
                except Exception:
                    pass
            try:
                out, err = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except Exception:
                    pass
                proc.wait(timeout=5)
                return {"error": f"Python 执行超时({timeout}s)"}, False
            out = out or ""
            err = err or ""
            if len(out) > 30000:
                out = out[:30000] + "\n[输出截断]"
            if len(err) > 5000:
                err = err[:5000] + "\n[截断]"
            rc = proc.returncode
            if rc != 0:
                return {"returncode": rc, "stdout": out, "stderr": err}, True
            return {"returncode": 0, "stdout": out}, True
        except subprocess.TimeoutExpired:
            return {"error": f"Python 执行超时({timeout}s)"}, False
        except Exception as e:
            return {"error": f"Python 执行失败: {str(e)}"}, False
        finally:
            try:
                if os.path.exists(tmp_py):
                    os.remove(tmp_py)
            except Exception:
                pass

    # ── run_command（沙盒）──
    def run_command(self, cmd, timeout=30, cwd=None, encoding="utf-8"):
        """沙盒模式执行命令：路径拦截 + Job Object。"""
        cmd = (cmd or "").strip()
        if not cmd:
            return {"error": "命令为空"}, False
        # 路径拦截
        ok, reason = _sandbox_command_guard(cmd, self.sandbox_dir)
        if not ok:
            return {"error": f"沙盒拦截：{reason}", "sandboxed": True}, False
        workdir = cwd or self.sandbox_dir
        os.makedirs(workdir, exist_ok=True)
        job = self._apply_job_object()
        try:
            proc = subprocess.Popen(
                cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                encoding=encoding, errors="replace", cwd=workdir)
            if job is not None and proc.pid:
                try:
                    import win32api
                    import win32con
                    _proc_handle = win32api.OpenProcess(win32con.PROCESS_ALL_ACCESS, False, proc.pid)
                    self._assign_to_job(job, _proc_handle)
                    win32api.CloseHandle(_proc_handle)
                except Exception:
                    pass
            try:
                out, err = proc.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except Exception:
                    pass
                proc.wait(timeout=5)
                return {"error": f"命令执行超时({timeout}s)"}, False
            out = out or ""
            err = err or ""
            if len(out) > 30000:
                out = out[:30000] + "\n[输出截断]"
            if len(err) > 5000:
                err = err[:5000] + "\n[截断]"
            rc = proc.returncode
            if rc != 0:
                return {"returncode": rc, "stdout": out, "stderr": err}, True
            return {"returncode": 0, "stdout": out}, True
        except subprocess.TimeoutExpired:
            return {"error": f"命令执行超时({timeout}s)"}, False
        except Exception as e:
            return {"error": f"命令执行失败: {str(e)}"}, False


# ─── 高层判定：resolve_sandbox ─────────────────────────────────────────────

def resolve_sandbox(config_data, requested_mode=None, current_project=None):
    """解析当前应使用的沙盒状态。

    返回: (sandbox_or_None, mode_str, reason)
      - sandbox_or_None: Sandbox 实例（沙盒模式）或 None（任意访问/信任）
      - mode_str: 'sandbox' | 'any_access'
      - reason: 判定说明（供提示用户）

    规则：
      - 外部 API（非公司环境）→ 强制沙盒（忽略 requested_mode）
      - 公司环境 → 按 requested_mode（'sandbox'/'any_access'），缺省用 sandbox.default_mode
      - sandbox.enabled=false → 永远任意访问
    """
    config = config_data or {}
    sbx = config.get('sandbox', {}) or {}
    if not sbx.get('enabled', True):
        return None, 'any_access', '沙盒功能已关闭'

    api_url = config.get('api_url', '')
    trusted = sbx.get('trusted_ai_hosts', []) or []
    sb_dir = sbx.get('sandbox_dir', '') or os.path.join(tempfile.gettempdir(), 'chipagent_sandbox')
    default_mode = sbx.get('default_mode', 'any_access')

    trusted_flag = is_trusted_ai(api_url, trusted)

    if not trusted_flag:
        # 外部 API → 强制沙盒
        return Sandbox(sb_dir, sbx), 'sandbox', '当前为外部 API，强制沙盒模式，只能访问沙盒目录'

    # 公司环境 → 按请求
    mode = requested_mode or default_mode
    if mode == 'sandbox':
        return Sandbox(sb_dir, sbx), 'sandbox', '当前为公司环境，已切换沙盒模式（仅访问沙盒目录）'
    return None, 'any_access', '当前为公司环境，任意访问模式'