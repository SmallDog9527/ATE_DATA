"""
TMS 客户端模块 — 负责与 Winner Solution 通信
包含 RSA 加密登录、数据查询、统计分析
"""

import os
import re
import base64
import time
import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding


class TMSClient:
    """Winner Solution TMS 客户端"""
    
    BASE_URL = os.environ.get('TMS_BASE_URL', 'http://192.168.1.200:8085').rstrip('/')
    
    def __init__(self, username: str = '', password: str = '', base_url: str = ''):
        # 账号 = 邮箱前缀（whoami /upn 推导），显式传入优先
        import services.tms_client as _tc
        self.username = username or getattr(_tc, 'DEFAULT_USERNAME', '') or os.environ.get('TMS_USERNAME', '')
        self.password = password or getattr(_tc, 'DEFAULT_PASSWORD', '')
        self.base_url = (base_url or self.BASE_URL).rstrip('/')
        self.client = httpx.Client(timeout=120, follow_redirects=False)
        self._logged_in = False
        self._last_login = 0
    
    def _encrypt_password(self, password: str, pubkey_b64: str) -> str:
        """使用 PKCS1v15 加密密码"""
        try:
            pubkey_der = base64.b64decode(pubkey_b64)
            pubkey = serialization.load_der_public_key(pubkey_der)
            encrypted = pubkey.encrypt(password.encode('utf-8'), padding.PKCS1v15())
            return base64.b64encode(encrypted).decode('ascii')
        except Exception as e:
            raise ValueError(f"密码加密失败: {e}")
    
    def login(self) -> dict:
        """登录 TMS（带重试，最多3次）"""
        last_error = ''
        for attempt in range(3):
            try:
                result = self._do_login()
                if result['ok']:
                    return result
                last_error = result.get('error', '未知错误')
            except Exception as e:
                last_error = str(e)
            # 失败后等3秒再试
            if attempt < 2:
                time.sleep(3)
        return {'ok': False, 'error': f'登录失败(重试3次): {last_error}'}
    
    def _do_login(self) -> dict:
        """单次登录尝试"""
        try:
            login_page = self.client.get(f'{self.base_url}/newlogin.do')
            pk_match = re.search(r'id="publickey"[^>]*value="([^"]+)"', login_page.text)
            if not pk_match:
                return {'ok': False, 'error': '无法获取 publickey'}
            
            pubkey_b64 = pk_match.group(1)
            encrypted = self._encrypt_password(self.password, pubkey_b64)
            
            form_data = {
                'username': self.username,
                'password': encrypted,
                'publickey': pubkey_b64,
                'fallbackUrl': '/newindex.do',
                'rememberMe': 'false',
            }
            login_res = self.client.post(f'{self.base_url}/login.do', data=form_data)
            
            if 'newindex.do' in login_res.headers.get('location', ''):
                self._logged_in = True
                self._last_login = time.time()
                return {'ok': True, 'msg': '登录成功'}
            else:
                return {'ok': False, 'error': '登录失败，请检查账号密码'}
        except Exception as e:
            return {'ok': False, 'error': str(e)}
    
    def ensure_login(self) -> dict:
        """确保已登录（5分钟内不重复登录）"""
        if self._logged_in and time.time() - self._last_login < 300:
            return {'ok': True}
        return self.login()
    
    def query_all(self, product: str = '', datatype: str = '0', rpp: int = 5000, progress_callback=None) -> dict:
        """查询全部数据（pqGrid参数，自动分批）
        
        Args:
            product: 搜索关键词（按field12程序名匹配）
            datatype: 数据类别（2026-10-28 实测）: 0=UCD-FT量产FT, 4=UCD-CP量产CP(60万行),
                9=HTJS/CM/chipex/LBS等厂CP, 5=DBH-WAT, 1/2=工程/内部数据
            rpp: 每批行数（>10000可能超时，建议5000）
            progress_callback: 进度回调函数(current, total, page)
        """
        import json as _json
        
        # 登录（带重试，先检查是否已登录）
        def do_login_with_retry():
            # 先尝试 ensure_login（不重复登录）
            auth = self.ensure_login()
            if auth['ok']:
                return True
            # 如果 ensure_login 失败，尝试完整重新登录
            for _ in range(3):
                auth = self.login()
                if auth['ok']:
                    return True
                time.sleep(3)
            return False
        
        if not do_login_with_retry():
            return {'ok': False, 'error': '登录失败(重试3次)'}
        
        all_rows = []
        page = 1
        total = 0
        # 断点续传：记录已拉到的 ID，避免重复
        seen_ids = set()
        # 连续失败次数
        fail_count = 0
        
        while True:
            params = {
                'pq_datatype': 'JSON',
                'pq_curpage': page,
                'pq_rpp': rpp,
                'datatype': datatype,
                'subids': '',
                'folder': '0',
                'uid': '123',
                'teststate': '',
            }
            if product:
                params['pq_filter'] = _json.dumps({
                    'mode': 'AND',
                    'data': [{'dataIndx': 'field12', 'condition': 'contain', 'value': product, 'dataType': 'string'}]
                }, ensure_ascii=False)
            
            # 带重试的请求（最多3次）
            data = None
            for attempt in range(3):
                try:
                    res = self.client.get(
                        f'{self.base_url}/core/analysis/paging.do',
                        params=params,
                        headers={'Referer': f'{self.base_url}/core/analysis/plist.do?datatype=0'}
                    )
                    if res.status_code == 200:
                        data = res.json()
                        break
                    elif res.status_code in (401, 403, 500):
                        # session 过期，重新登录
                        if progress_callback:
                            progress_callback(len(all_rows), total, page)
                        if do_login_with_retry():
                            continue  # 登录成功后重试当前页
                        else:
                            return {'ok': False, 'error': '登录失败(重试3次)'}
                except Exception as e:
                    # 网络超时等错误
                    if attempt == 1:
                        # 中间一次失败，尝试重新登录
                        if do_login_with_retry():
                            continue
                    pass
                if attempt < 2:
                    time.sleep(3)
            
            if data is None:
                # 3次都失败，尝试重新登录后重试当前页
                fail_count += 1
                if fail_count >= 3:
                    # 连续3页失败，放弃
                    break
                # 重新登录
                if do_login_with_retry():
                    continue  # 不增加 page，重试当前页
                else:
                    break
            
            rows = data.get('data', [])
            total = data.get('totalRecords', 0)
            
            if not rows:
                # 没数据了，可能是最后一页或 session 又过期
                fail_count += 1
                if fail_count >= 3:
                    break
                # 重新登录后重试
                if do_login_with_retry():
                    continue
                else:
                    break
            
            # 重置失败计数
            fail_count = 0
            
            new_rows = 0
            for row in rows:
                # 安全转换数值字段（TMS返回的类型不一致）
                def safe_int(val):
                    try:
                        return int(float(val)) if val else 0
                    except (ValueError, TypeError):
                        return 0
                
                row_id = safe_int(row.get('id'))
                if row_id in seen_ids:
                    continue
                seen_ids.add(row_id)
                
                all_rows.append({
                    'id': row_id,
                    'name': str(row.get('name', '') or ''),
                    'field12': str(row.get('field12', '') or ''),
                    'field19': str(row.get('field19', '') or ''),
                    'field13': str(row.get('field13', '') or ''),
                    'field18': str(row.get('field18', '') or ''),
                    'field17': str(row.get('field17', '') or ''),
                    'field1': safe_int(row.get('field1')),   # 总测试数
                    'field2': safe_int(row.get('field2')),   # 通过数
                    'field3': safe_int(row.get('field3')),   # 失效数
                    'field5': float(row.get('field5', 0) or 0),  # 通过率%
                    'field11': str(row.get('field11', '') or ''),
                    'status': str(row.get('status', '') or ''),
                    # 2026-10-28 新增：区分 FT/CP 与晶圆号（MCP query_tms_data 用）
                    'teststate': str(row.get('teststate', '') or row.get('field10', '') or ''),
                    'wafer': str(row.get('waferid', '') or ''),
                    'factory': str(row.get('factory', '') or row.get('field18', '') or ''),
                    'lot': str(row.get('lotid', '') or ''),
                    'station': str(row.get('station', '') or ''),
                    'date': str(row.get('date', '') or ''),
                    'edate': str(row.get('edate', '') or ''),
                })
                new_rows += 1
            
            # 进度回调
            if progress_callback:
                progress_callback(len(all_rows), total, page)
            
            if len(all_rows) >= total:
                break
            page += 1
        
        return {'ok': True, 'data': all_rows, 'total': len(all_rows)}
    
    def close(self):
        """关闭连接"""
        try:
            self.client.close()
        except Exception:
            pass
    
    def get_stats(self, product: str = '', datatype: str = '0') -> dict:
        """获取统计数据（按批次分组、top fail、良率趋势）
        
        字段: field1=总测试数, field2=通过数, field3=失效数, field5=通过率%
        """
        result = self.query_all(product, datatype)
        if not result['ok']:
            return result
        
        rows = result['data']
        lots_map = {}
        
        for row in rows:
            lot_id = row.get('field13', '') or 'unknown'
            if lot_id not in lots_map:
                lots_map[lot_id] = {
                    'lot': lot_id,
                    'product': row.get('field19', '') or '',
                    'program': row.get('field12', '') or '',
                    'tests': [],
                    'total_pass': 0,
                    'total_tests': 0,
                    'dates': set(),
                }
            lots_map[lot_id]['tests'].append(row)
            lots_map[lot_id]['total_pass'] += int(row.get('field2', 0) or 0)   # 通过数
            lots_map[lot_id]['total_tests'] += int(row.get('field1', 0) or 0)  # 总测试数
            if row.get('date'):
                lots_map[lot_id]['dates'].add(row['date'][:10])
        
        lots = []
        for lot in lots_map.values():
            total = lot['total_tests']
            fail = total - lot['total_pass']
            lot['total_fail'] = fail
            lot['yield'] = round(lot['total_pass'] / total * 100, 2) if total > 0 else 0
            lot['total'] = total
            lot['dates'] = sorted(lot['dates'])
            lots.append(lot)
        
        # 按日期统计良率趋势
        date_map = {}
        for row in rows:
            date = (row.get('date', '') or '')[:10]
            if not date:
                continue
            if date not in date_map:
                date_map[date] = {'pass': 0, 'tests': 0}
            date_map[date]['pass'] += int(row.get('field2', 0) or 0)
            date_map[date]['tests'] += int(row.get('field1', 0) or 0)
        
        trends = []
        for date in sorted(date_map.keys()):
            d = date_map[date]
            total = d['tests']
            trends.append({
                'date': date,
                'yield': round(d['pass'] / total * 100, 2) if total > 0 else 0,
                'pass': d['pass'],
                'fail': total - d['pass'],
            })
        
        # Top Fail 分析（按程序分组）
        prog_map = {}
        for row in rows:
            prog = row.get('field12', '') or 'OTHER'
            if prog not in prog_map:
                prog_map[prog] = {'seq': prog, 'fail': 0, 'total': 0}
            pass_count = int(row.get('field2', 0) or 0)
            total_count = int(row.get('field1', 0) or 0)
            prog_map[prog]['fail'] += total_count - pass_count
            prog_map[prog]['total'] += total_count
        
        top_fails = sorted(prog_map.values(), key=lambda x: x['fail'], reverse=True)
        for item in top_fails:
            item['fail_rate'] = round(item['fail'] / item['total'] * 100, 2) if item['total'] > 0 else 0
        
        total_pass = sum(l['total_pass'] for l in lots)
        total_tests = sum(l['total_tests'] for l in lots)
        total_fail = total_tests - total_pass
        
        return {
            'ok': True,
            'data': {
                'lots': lots,
                'trends': trends,
                'top_fails': top_fails,
                'total': result['total'],
                'pass': total_pass,
                'fail': total_fail,
                'yield': round(total_pass / max(total_tests, 1) * 100, 2),
            }
        }
    
    def close(self):
        """关闭客户端"""
        self.client.close()
