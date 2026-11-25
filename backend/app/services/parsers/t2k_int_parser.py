"""
t2k_int_parser.py - Parser for T2K internal CSV CP datalog files.

Handles files matching the pattern:
- Header contains 'Tester  Name :', 'Program Name :', 'Lot   Number :', 'Board id :'
- Limits at lines with 'USL' and 'LSL'
- Data records with site prefix (e.g. s1, s2, ...) and X/Y coordinates
- Footer containing 'Stop DATE', 'TOTAL HW BIN', 'SPCL_WFID', 'STDF_INFO'
"""

import io
import os
import re
import zipfile
import pandas as pd
from typing import Optional
from app.services.parsers.base import ParsedData
from app.services.parsers.identity import normalize_wafer_id, extract_wafer_from_filename


def _clean_str(val: str) -> str:
    return val.strip().strip('"').strip("'")


def _safe_float(val: str) -> Optional[float]:
    v = _clean_str(val)
    if not v or v.lower() in ('nan', 'null', 'none', '-'):
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _safe_int(val: str) -> Optional[int]:
    v = _clean_str(val)
    if not v:
        return None
    try:
        return int(float(v))
    except ValueError:
        return None


def _parse_bracket_list(line: str) -> list[str]:
    """
    Extract values inside or after brackets like:
    'Hard Bin [ 1, 65535, 2, ...' or 'Bin Name [ PASS, ERROR_BIN, ...'
    """
    if '[' in line:
        line = line[line.find('[') + 1:]
    if ']' in line:
        line = line[:line.rfind(']')]
    parts = line.split(',')
    return [_clean_str(p) for p in parts if _clean_str(p)]


def parse_t2k_int(filepath: str, tester: str = "T2K_INT") -> ParsedData:
    """
    Parse a T2K internal format CSV (or zipped CSV) file.
    Returns ParsedData populated with metadata, limits, bin definitions, and data DataFrame.
    """
    result = ParsedData()
    result.tester = tester
    result.test_stage = "CP"

    filename = os.path.basename(filepath)
    raw_lines: list[str] = []

    # Handle zip archive or plain CSV
    if filepath.lower().endswith(".zip"):
        try:
            with zipfile.ZipFile(filepath, 'r') as zf:
                csv_members = [m for m in zf.namelist() if m.lower().endswith('.csv')]
                target_member = csv_members[0] if csv_members else zf.namelist()[0]
                with zf.open(target_member) as f:
                    content = f.read().decode('utf-8', errors='ignore')
                    raw_lines = content.splitlines()
                filename = os.path.basename(target_member)
        except Exception as e:
            return ParsedData(error=f"Failed to read zip archive: {e}")
    else:
        try:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                raw_lines = [line.rstrip('\r\n') for line in f]
        except Exception as e:
            return ParsedData(error=f"Failed to read file: {e}")

    if not raw_lines:
        return ParsedData(error="File is empty")

    header_meta: dict[str, str] = {}
    param_names: list[str] = []
    param_units: dict[str, str] = {}
    param_ul: dict[str, float] = {}
    param_ll: dict[str, float] = {}
    bin_definitions: dict[int, dict] = {}

    data_rows: list[list] = []
    data_start_idx = 11  # 0-indexed line 12 is usually first data row
    footer_start_idx = len(raw_lines)

    # 1. Parse Header Lines (Rows 1 to 11)
    for idx in range(min(12, len(raw_lines))):
        line = raw_lines[idx].strip()
        if not line:
            continue
        cols = [c.strip() for c in line.split(',')]

        col0 = cols[0] if cols else ''
        if ':' in col0:
            k, v = col0.split(':', 1)
            header_meta[k.strip().lower()] = v.strip()

        # Row 8 (0-indexed 7): Parameter names starting at col 5
        if idx == 7:
            param_names = [c for c in cols[5:] if c]

        # Row 9 (0-indexed 8): Units starting at col 5
        elif idx == 8:
            for p_idx, unit in enumerate(cols[5:5 + len(param_names)]):
                if p_idx < len(param_names) and unit:
                    param_units[param_names[p_idx]] = unit

        # Row 10 (0-indexed 9): USL
        elif idx == 9:
            for p_idx, u_val in enumerate(cols[5:5 + len(param_names)]):
                if p_idx < len(param_names):
                    flt_val = _safe_float(u_val)
                    if flt_val is not None:
                        param_ul[param_names[p_idx]] = flt_val

        # Row 11 (0-indexed 10): LSL
        elif idx == 10:
            for p_idx, l_val in enumerate(cols[5:5 + len(param_names)]):
                if p_idx < len(param_names):
                    flt_val = _safe_float(l_val)
                    if flt_val is not None:
                        param_ll[param_names[p_idx]] = flt_val

    # 2. Extract Die Data Rows (starts around line index 11)
    for idx in range(data_start_idx, len(raw_lines)):
        line = raw_lines[idx].strip()
        if not line:
            continue
        cols = [c.strip() for c in line.split(',')]
        c0 = cols[0]

        # Die rows start with s1, s2, s3, etc. or a numeric site
        is_site_row = (c0.lower().startswith('s') and c0[1:].isdigit()) or c0.isdigit()
        if is_site_row and len(cols) >= 5:
            site_val = int(c0[1:]) if c0.lower().startswith('s') else int(c0)
            x_coord = _safe_int(cols[1])
            y_coord = _safe_int(cols[2])
            soft_bin = _safe_int(cols[3])
            hard_bin = _safe_int(cols[4])

            # Numeric test values
            vals = []
            for val_str in cols[5:5 + len(param_names)]:
                vals.append(_safe_float(val_str))
            # Pad if fewer columns than params
            if len(vals) < len(param_names):
                vals.extend([None] * (len(param_names) - len(vals)))

            data_rows.append([site_val, soft_bin, x_coord, y_coord, hard_bin] + vals)
        else:
            # Data records ended, footer begins
            footer_start_idx = idx
            break

    # 3. Parse Footer Information
    stop_date: Optional[str] = None
    stop_time: Optional[str] = None
    spcl_wfid: Optional[str] = None
    stdf_meta: dict[str, str] = {}

    hard_bin_list: list[int] = []
    soft_bin_list: list[int] = []
    bin_name_list: list[str] = []

    for idx in range(footer_start_idx, len(raw_lines)):
        line = raw_lines[idx].strip()
        if not line:
            continue

        if 'Stop   DATE' in line or 'Stop DATE' in line:
            parts = line.split(':')
            if len(parts) > 1:
                stop_date = parts[1].split(',')[0].strip()
        elif 'Stop   TIME' in line or 'Stop TIME' in line:
            parts = line.split(':')
            if len(parts) > 1:
                stop_time = ':'.join(parts[1:]).split(',')[0].strip()

        elif 'Hard Bin [' in line:
            vals = _parse_bracket_list(line)
            hard_bin_list = [_safe_int(v) for v in vals if _safe_int(v) is not None]
        elif 'Soft Bin [' in line:
            vals = _parse_bracket_list(line)
            soft_bin_list = [_safe_int(v) for v in vals if _safe_int(v) is not None]
        elif 'Bin Name [' in line:
            bin_name_list = _parse_bracket_list(line)

        elif 'SPCL_WFID' in line:
            parts = re.split(r'[\s,]+', line)
            if len(parts) > 1 and parts[1]:
                spcl_wfid = parts[1].strip()

        elif '=' in line:
            parts = line.split('=', 1)
            k = parts[0].strip().split(',')[0].strip().upper()
            v = parts[1].strip().split(',')[0].strip()
            if k and v:
                stdf_meta[k] = v

    # Construct Bin Definitions
    if soft_bin_list:
        for b_idx, s_bin in enumerate(soft_bin_list):
            h_bin = hard_bin_list[b_idx] if b_idx < len(hard_bin_list) else None
            b_name = bin_name_list[b_idx] if b_idx < len(bin_name_list) else f"BIN_{s_bin}"
            bin_definitions[s_bin] = {
                "name": b_name,
                "hard_bin": h_bin,
            }

    # 4. Resolve Metadata
    # Tester & Prober
    tester_info = header_meta.get('tester  name') or header_meta.get('tester name') or ''
    if ' ' in tester_info:
        t_parts = tester_info.split()
        result.mp_tester = t_parts[0]
        if len(t_parts) > 1:
            result.handler = t_parts[1]
    elif tester_info:
        result.mp_tester = tester_info

    if not result.handler and 'HAND_ID' in stdf_meta:
        result.handler = stdf_meta['HAND_ID']

    # Program
    result.program = header_meta.get('program name') or stdf_meta.get('JOB_NAM') or ''

    # Lot ID
    raw_lot = stdf_meta.get('LOT_ID') or header_meta.get('lot   number') or header_meta.get('lot number') or ''
    if raw_lot:
        # Standardize: if ends with .00B or similar sublot, extract base lot while preserving sublot
        result.lot_id = raw_lot.strip()

    # Board ID
    result.probecard = header_meta.get('board id') or stdf_meta.get('CARD_ID') or ''

    # Dates and Times
    start_date = header_meta.get('start  date') or header_meta.get('start date') or ''
    start_time = header_meta.get('start  time') or header_meta.get('start time') or ''
    start_date_norm = start_date.replace('.', '-').replace('/', '-')

    if start_date_norm:
        result.test_date = start_date_norm
    if start_date_norm and start_time:
        result.beginning_time = f"{start_date_norm} {start_time}"

    stop_date_norm = (stop_date or start_date).replace('.', '-').replace('/', '-')
    if stop_date_norm and stop_time:
        result.ending_time = f"{stop_date_norm} {stop_time}"

    # Wafer ID
    wafer_val = None
    if spcl_wfid:
        wafer_val = normalize_wafer_id(spcl_wfid)
    if not wafer_val:
        wafer_val = extract_wafer_from_filename(filename, result.lot_id)
    result.wafer_id = wafer_val or ""

    # Populate Limits & Bin Definitions
    result.param_names = param_names
    result.param_units = param_units
    result.param_ul = param_ul
    result.param_ll = param_ll
    result.bin_definitions = bin_definitions

    # 5. Build DataFrame
    columns = ['SITE_NUM', 'SOFT_BIN', 'X_COORD', 'Y_COORD', 'HARD_BIN'] + param_names
    if data_rows:
        df = pd.DataFrame(data_rows, columns=columns)
        # Ensure coordinate & bin types
        for col_name in ['SITE_NUM', 'SOFT_BIN', 'X_COORD', 'Y_COORD', 'HARD_BIN']:
            df[col_name] = pd.to_numeric(df[col_name], errors='coerce')
        result.data = df
    else:
        result.data = pd.DataFrame(columns=columns)
        result.error = "No valid die test records found"

    return result
