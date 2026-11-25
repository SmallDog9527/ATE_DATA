"""批次解析模块

从TMS文件名和程序名中提取：
1. 批次号（晶圆批号）
2. 温度类型（常温V/低温L/高温H）
3. 测试类型（FT量产/QA质检/RT重测/CORR校正/EQC质检）
"""

import re


def extract_batch_id(filename: str) -> str:
    """从文件名提取批次号（晶圆批号）
    
    支持两种工厂格式：
    UCD-FT: 4299580_HMC2449014C000_FT_20250106044043.zip → HMC2449014C000
    CMC:    T1_FT20260514013_1B3A60_FT1.zip              → 1B3A60
    """
    name = filename.replace('.zip', '')
    parts = name.split('_')
    
    # UCD-FT: HMC开头的部分
    for part in parts:
        if part.startswith('HMC'):
            return part
    
    # CMC: 取第二段之后的纯字母数字段（如1B3A60）
    # 格式: T1_FT20260514013_1B3A60_FT1 → 1B3A60
    for part in parts:
        # 跳过T1/T2, FT+日期, FT1/RT1/EQC等类型标识
        if re.match(r'^T[12]$', part):
            continue
        if re.match(r'^FT\d{8,}', part):
            continue
        if part in ('FT1', 'FT2', 'FT3', 'FT4', 'RT1', 'RT2', 'RT3', 
                     'EQC', 'EQC1', 'EQC2', 'EQC3', 'FTC', 'FTH', 'FTH1',
                     'QAC', 'QAH', 'QA', 'CORR', 'POSTOS', 'MAINT', 'MF',
                     'TRYRUN', 'GT', 'FT', 'RT', 'BIN6', 'TEST', 'FLOW',
                     'CORR_MANUAL', 'EQC_MANUAL', 'FTC_R1', 'FTH_R1', 
                     'FTH_R2', 'FTH_R3', 'QAC_R1', 'QA_R1', 'FT_R1', 'RT_R1'):
            continue
        if re.match(r'^[A-Z]+\d*$', part) and len(part) <= 4:
            continue
        if re.match(r'^\d{14}$', part):  # 时间戳
            continue
        if re.match(r'^\d+$', part) and len(part) <= 8:  # 序号如4299580
            continue
        # 剩下的就是批次号
        if re.match(r'^[A-Z0-9]+$', part) and len(part) >= 4:
            return part
    
    return ''


def get_temp_type(program_name: str) -> str:
    """从程序名提取温度类型
    
    V = 常温, L = 低温, H = 高温
    
    例：
    IP601_104DC_A01_V03.pgs      → 常温
    IP601_104DC_A02_L03_QA.pgs   → 低温
    IP601_104DC_A03_H03.pgs      → 高温
    HL8743SC01_201DZ_A00_V04.pgs → 常温
    HL8743SC01_201DZ_A00_L04.pgs → 低温
    HL8743SC01_201DZ_A00_H04.pgs → 高温
    """
    # 匹配 _V 数字, _L 数字, _H 数字（不区分大小写）
    m = re.search(r'_([VLH])(\d+)', program_name, re.IGNORECASE)
    if m:
        return m.group(1).upper()
    
    # 也检查 _V后面不带数字的情况
    m = re.search(r'_([VLH])(?:_|\.|$|\s)', program_name, re.IGNORECASE)
    if m:
        return m.group(1).upper()
    
    return ''  # 无法识别


def get_version(program_name: str) -> str:
    """从程序名提取版本号
    
    IP601_104DC_A01_V03.pgs      → V03
    HL8743SC01_201DZ_A00_L04_QA  → L04
    """
    m = re.search(r'_([VLH])(\d+)', program_name, re.IGNORECASE)
    if m:
        return m.group(1).upper() + m.group(2)  # 如 "V03"
    return ''


def is_qa(program_name: str) -> bool:
    """判断是否是QA程序"""
    return '_QA' in program_name.upper() or '_QA.' in program_name.upper()


def get_test_type(filename: str) -> str:
    """从文件名提取测试类型
    
    FT1/FT  = 量产测试
    RT1/RT2 = 重测
    EQC     = 质检  
    QA      = QA测试
    CORR    = 校正
    """
    name = filename.upper()
    if 'CORR' in name:
        return 'CORR'
    if 'EQC' in name:
        return 'EQC'
    if '_QA' in name or 'QAC' in name or 'QAH' in name:
        return 'QA'
    if re.search(r'_RT\d', name):
        return 'RT'
    if re.search(r'_FT\d', name) or '_FT_' in name or '_FTC' in name or '_FTH' in name:
        return 'FT'
    return 'OTHER'


def parse_record(row: dict) -> dict:
    """解析一条TMS记录，返回包含批次信息的字典
    
    输入row需要有: name(文件名), field12(程序名)
    返回: {
        batch_id: 批次号,
        temp: 温度类型(V/L/H),
        version: 版本号(如V03),
        is_qa: 是否QA,
        test_type: 测试类型(FT/RT/EQC/CORR/QA),
    }
    """
    filename = row.get('name', '') or ''
    program = row.get('field12', '') or ''
    
    return {
        'batch_id': extract_batch_id(filename),
        'temp': get_temp_type(program),
        'version': get_version(program),
        'is_qa': is_qa(program),
        'test_type': get_test_type(filename),
    }
