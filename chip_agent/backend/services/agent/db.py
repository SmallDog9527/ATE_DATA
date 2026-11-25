"""
SQLite 数据库管理器
存储 TMS 基础数据 + FTP 文件元数据
支持增量更新、快速查询
"""

import os
import json
import sqlite3
import threading
from datetime import datetime
from typing import Optional


# 数据库路径：运行时数据放用户主目录 ~/.chipagent/（不进安装包，可写、持久）
# 兼容 PyInstaller / 源码 / 内嵌Python 三种运行方式
_USER_DATA_DIR = os.path.join(os.path.expanduser("~"), ".chipagent")
os.makedirs(_USER_DATA_DIR, exist_ok=True)
DB_PATH = os.path.join(_USER_DATA_DIR, "chip_agent.db")


class DBManager:
    """SQLite 数据库管理器"""
    
    def __init__(self):
        self.db_path = DB_PATH
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._local = threading.local()
        self._init_db()
    
    def _get_conn(self):
        """获取线程本地连接"""
        if not hasattr(self._local, 'conn') or self._local.conn is None:
            self._local.conn = sqlite3.connect(self.db_path)
            self._local.conn.row_factory = sqlite3.Row
            self._local.conn.execute("PRAGMA journal_mode=WAL")
        return self._local.conn
    
    def _init_db(self):
        """初始化数据库表"""
        conn = self._get_conn()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS tms_base_data (
                id          INTEGER PRIMARY KEY,
                name        TEXT,
                field12     TEXT,
                field19     TEXT,
                field18     TEXT,
                field17     TEXT,
                field1      INTEGER DEFAULT 0,
                field2      INTEGER DEFAULT 0,
                field3      INTEGER DEFAULT 0,
                field5      REAL DEFAULT 0,
                date        TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_tms_date ON tms_base_data(date);
            CREATE INDEX IF NOT EXISTS idx_tms_field12 ON tms_base_data(field12);
            CREATE INDEX IF NOT EXISTS idx_tms_field19 ON tms_base_data(field19);
            
            CREATE TABLE IF NOT EXISTS ftp_files (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                factory       TEXT,
                product       TEXT,
                filename      TEXT,
                ftp_path      TEXT,
                file_size     INTEGER DEFAULT 0,
                file_date     TEXT,
                file_type     TEXT,
                is_downloaded INTEGER DEFAULT 0,
                local_path    TEXT,
                is_analyzed   INTEGER DEFAULT 0,
                is_cleaned    INTEGER DEFAULT 0,
                synced_at     TEXT,
                UNIQUE(factory, product, filename)
            );
            
            CREATE INDEX IF NOT EXISTS idx_ftp_factory ON ftp_files(factory);
            CREATE INDEX IF NOT EXISTS idx_ftp_product ON ftp_files(product);
            CREATE INDEX IF NOT EXISTS idx_ftp_date ON ftp_files(file_date);
        """)
        conn.commit()
    
    # ========== TMS 基础数据 ==========
    
    def insert_tms_batch(self, rows: list):
        """批量插入 TMS 数据"""
        conn = self._get_conn()
        conn.executemany("""
            INSERT OR REPLACE INTO tms_base_data 
            (id, name, field12, field19, field18, field17, field1, field2, field3, field5, date)
            VALUES (:id, :name, :field12, :field19, :field18, :field17, :field1, :field2, :field3, :field5, :date)
        """, rows)
        conn.commit()
    
    def get_tms_count(self) -> int:
        """获取 TMS 记录总数"""
        conn = self._get_conn()
        return conn.execute("SELECT COUNT(*) FROM tms_base_data").fetchone()[0]
    
    def query_tms(self, product: str = '', date_from: str = '', date_to: str = '', limit: int = 1000) -> list:
        """查询 TMS 数据"""
        conn = self._get_conn()
        sql = "SELECT * FROM tms_base_data WHERE 1=1"
        params = []
        
        if product:
            sql += " AND (field12 LIKE ? OR name LIKE ?)"
            params.extend([f'%{product}%', f'%{product}%'])
        if date_from:
            sql += " AND date >= ?"
            params.append(date_from)
        if date_to:
            sql += " AND date <= ?"
            params.append(date_to)

        sql += " ORDER BY date DESC LIMIT ?"
        params.append(limit)

        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    
    def get_tms_stats(self, product: str = '') -> dict:
        """获取 TMS 统计信息
        field1=总测试数, field2=通过数, field3=失效数, field5=通过率%
        """
        conn = self._get_conn()
        sql = """
            SELECT 
                COUNT(*) as total_batches,
                COALESCE(SUM(field2), 0) as total_pass,
                COALESCE(SUM(field1), 0) as total_tests,
                COUNT(DISTINCT field18) as factory_count
            FROM tms_base_data WHERE 1=1
        """
        params = []
        
        if product:
            sql += " AND (field12 LIKE ? OR name LIKE ?)"
            params.extend([f'%{product}%', f'%{product}%'])

        row = conn.execute(sql, params).fetchone()
        return {
            'total_batches': row[0],
            'total_pass': row[1],
            'total_tests': row[2],
            'factory_count': row[3],
            'yield': round(row[1] / row[2] * 100, 2) if row[2] > 0 else 0
        }
    
    def get_batches(self, product: str = '', limit: int = 10000) -> list:
        """按批次分组查询（批次号+版本号），返回矩阵数据
        
        每个批次包含: 常温/低温/高温的良率
        返回: [
            {
                'batch_id': '1B3A60',
                'version': 'V04',
                'factory': 'CMC',
                'product': 'HL8743SC01',
                'date': '2026-05-26',
                'temp_v': {'total': N, 'pass': N, 'yield': N%},
                'temp_l': {'total': N, 'pass': N, 'yield': N%},
                'temp_h': {'total': N, 'pass': N, 'yield': N%},
                'overall_yield': N%,
                'is_automotive': True/False,
            },
            ...
        ]
        """
        from .batch_parser import extract_batch_id, get_temp_type, get_version, get_test_type
        
        conn = self._get_conn()
        sql = "SELECT * FROM tms_base_data WHERE 1=1"
        params = []
        
        if product:
            sql += " AND (field12 LIKE ? OR name LIKE ?)"
            params.extend([f'%{product}%', f'%{product}%'])

        sql += " ORDER BY date DESC LIMIT ?"
        params.append(limit)

        rows = conn.execute(sql, params).fetchall()
        rows = [dict(r) for r in rows]
        
        # 按批次号+版本号分组
        batches = {}
        for r in rows:
            batch_id = extract_batch_id(r.get('name', ''))
            # 部分数据文件名不含批次号，批次在 field17（ROOT@产品@批次 → KF00916）或文件名开头
            if not batch_id:
                f17 = r.get('field17', '') or ''
                if '@' in f17:
                    batch_id = f17.split('@')[-1]
                if not batch_id:
                    nm = (r.get('name', '') or '').split('_')[0]
                    batch_id = nm.split('-')[0]
            
            if not batch_id:
                prog = r.get('field12', '') or ''
                prog_parts = prog.split('_')
                if len(prog_parts) >= 3:
                    batch_id = prog_parts[1]
            if not batch_id:
                continue
            temp = get_temp_type(r.get('field12', ''))
            version = get_version(r.get('field12', ''))
            # 跳过重测/质检/校正
            parsed_tt = get_test_type(r.get('name', ''))
            if parsed_tt in ('RT', 'EQC', 'CORR'):
                continue

            key = f"{batch_id}_{version}"
            if key not in batches:
                # 从程序名提取产品名（下划线前的第一段，如 HL5301FN01）
                program = r.get('field12', '') or ''
                product_name = program.split('_')[0] if program else ''

                batches[key] = {
                    'batch_id': batch_id,
                    'version': version,
                    'factory': r.get('field18', ''),
                    'product': product_name or r.get('field19', ''),
                    'date': r.get('date', ''),
                    'temp_v': {'total': 0, 'pass': 0},
                    'temp_l': {'total': 0, 'pass': 0},
                    'temp_h': {'total': 0, 'pass': 0},
                }

            temp_key = f'temp_{temp.lower()}' if temp in ('V', 'L', 'H') else None
            if temp_key:
                batches[key][temp_key]['total'] += r.get('field1', 0) or 0
                batches[key][temp_key]['pass'] += r.get('field2', 0) or 0

        # 计算良率
        result = []
        for b in batches.values():
            temps_found = 0
            total_all = 0
            pass_all = 0
            for tkey in ('temp_v', 'temp_l', 'temp_h'):
                t = b[tkey]
                if t['total'] > 0:
                    t['yield'] = round(t['pass'] / t['total'] * 100, 2)
                    temps_found += 1
                    total_all += t['total']
                    pass_all += t['pass']
                else:
                    t['yield'] = 0
            b['overall_yield'] = round(pass_all / total_all * 100, 2) if total_all > 0 else 0
            b['is_automotive'] = False
            result.append(b)
        return result
    
    def get_batch_details(self, batch_id: str, version: str = '') -> list:
        """查询某个批次的明细记录
        
        返回该批次下所有测试记录（含RT/EQC等全部类型）
        """
        from .batch_parser import extract_batch_id, get_version, get_temp_type, get_test_type
        
        conn = self._get_conn()
        rows = conn.execute(
            "SELECT * FROM tms_base_data ORDER BY date DESC"
        ).fetchall()
        rows = [dict(r) for r in rows]
        
        result = []
        for r in rows:
            bid = extract_batch_id(r.get('name', ''))
            if bid != batch_id:
                continue
            ver = get_version(r.get('field12', ''))
            if version and ver != version:
                continue
            temp = get_temp_type(r.get('field12', ''))
            ttype = get_test_type(r.get('name', ''))
            field1 = int(float(r.get('field1', 0) or 0))
            field2 = int(float(r.get('field2', 0) or 0))
            field3 = int(float(r.get('field3', 0) or 0))
            yld = round(field2 / field1 * 100, 2) if field1 > 0 else 0
            result.append({
                'filename': r.get('name', ''),
                'date': (r.get('date', '') or '')[:10],
                'program': r.get('field12', ''),
                'product': (r.get('field12', '') or '').split('_')[0],
                'temp': temp,
                'test_type': ttype,
                'version': ver,
                'total': field1,
                'pass': field2,
                'fail': field3,
                'yield': yld,
                'factory': r.get('field18', ''),
            })
        return result
    
    def get_batch_count(self, product: str = '') -> int:
        """获取批次数（去重批次号+版本号）"""
        from .batch_parser import extract_batch_id, get_version, get_test_type
        
        conn = self._get_conn()
        sql = "SELECT name, field12 FROM tms_base_data WHERE 1=1"
        params = []
        
        if product:
            sql += " AND (field12 LIKE ? OR name LIKE ?)"
            params.extend([f'%{product}%', f'%{product}%'])
        
        rows = conn.execute(sql, params).fetchall()
        
        seen = set()
        for r in rows:
            r = dict(r)
            batch_id = extract_batch_id(r.get('name', ''))
            if not batch_id:
                continue
            test_type = get_test_type(r.get('name', ''))
            if test_type != 'FT':
                continue
            version = get_version(r.get('field12', ''))
            seen.add(f"{batch_id}_{version}")
        
        return len(seen)
    
    # ========== FTP 文件元数据 ==========
    
    def insert_ftp_files(self, files: list):
        """批量插入 FTP 文件元数据"""
        conn = self._get_conn()
        conn.executemany("""
            INSERT OR IGNORE INTO ftp_files 
            (factory, product, filename, ftp_path, file_size, file_date, file_type, synced_at)
            VALUES (:factory, :product, :filename, :ftp_path, :file_size, :file_date, :file_type, datetime('now','localtime'))
        """, files)
        conn.commit()
    
    def get_ftp_latest_date(self) -> str:
        """获取最新 FTP 文件日期"""
        conn = self._get_conn()
        row = conn.execute("SELECT MAX(file_date) FROM ftp_files").fetchone()
        return row[0] if row[0] else ''
    
    def query_ftp_files(self, factory: str = '', product: str = '') -> list:
        """查询 FTP 文件"""
        conn = self._get_conn()
        sql = "SELECT * FROM ftp_files WHERE 1=1"
        params = []
        
        if factory:
            sql += " AND factory = ?"
            params.append(factory)
        if product:
            sql += " AND product LIKE ?"
            params.append(f'%{product}%')
        
        sql += " ORDER BY file_date DESC"
        
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    
    def update_ftp_downloaded(self, file_id: int, local_path: str):
        """更新下载状态"""
        conn = self._get_conn()
        conn.execute("UPDATE ftp_files SET is_downloaded=1, local_path=? WHERE id=?", (local_path, file_id))
        conn.commit()
    
    def update_ftp_analyzed(self, file_id: int):
        """更新分析状态"""
        conn = self._get_conn()
        conn.execute("UPDATE ftp_files SET is_analyzed=1 WHERE id=?", (file_id,))
        conn.commit()
    
    def update_ftp_cleaned(self, file_id: int):
        """更新清理状态"""
        conn = self._get_conn()
        conn.execute("UPDATE ftp_files SET is_cleaned=1 WHERE id=?", (file_id,))
        conn.commit()


# 单例
db_manager = DBManager()
