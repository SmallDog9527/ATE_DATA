"""
density_fallback_parser.py  —  Universal Density Fallback Parser for ENG and non-standard ATE data.

Design:
1. Column density analysis across the entire file to locate the rectangular data matrix.
2. Locates data start row where density is high and multiple columns are numeric.
3. Locates or constructs parameter column headers while skipping limit/unit/numeric spec rows.
4. Auto-fills missing critical columns (defaults SITE_NUM=1, SOFT_BIN=1 if not found).
5. Extracts metadata (lot_id, wafer_id, program, test_date, SBin definitions) from header lines or filename tokens.
"""

import io
import math
import os
import zipfile
import re
import pandas as pd
from typing import Optional
from app.services.parsers.base import ParsedData
from app.services.parsers.acco_parser import parse_datetime_str, _extract_date_from_filename
from app.services.parsers.detector import detect_test_stage
from app.services.parsers.identity import resolve_lot_wafer


_LIMIT_ROW_KEYS: dict[str, list[str]] = {
    'upper': [
        'HLIMIT', 'LIMITU', 'UPPER LIMIT', 'USL', 'HIGH LIMIT', 'HI LIMIT',
        'UPPERLIMIT', 'UPPER_LIMIT', 'HIGH_LIMIT', 'HIGHL', 'MAX LIMIT',
        'MAX_LIMIT', 'LIMIT_H', 'LIMIT_U',
    ],
    'lower': [
        'LLIMIT', 'LIMITL', 'LOWER LIMIT', 'LSL', 'LOW LIMIT', 'LO LIMIT',
        'LOWERLIMIT', 'LOWER_LIMIT', 'LOW_LIMIT', 'LOWL', 'MIN LIMIT',
        'MIN_LIMIT', 'LIMIT_L',
    ],
    'unit': ['UNITS', 'UNIT'],
}

_AUX_NON_HEADER_PREFIXES: set[str] = {
    kw for kws in _LIMIT_ROW_KEYS.values() for kw in kws
} | {
    'SPEC', 'TARGET', 'TYP', 'TYPICAL', 'NOM', 'NOMINAL', 'MIN', 'MAX',
    'TESTNO', 'TEST NO', 'TEST NUMBER', 'TEST_NUM', 'TEST_NO', 'TEST#',
    'NUMBER', 'TNUM', 'PAT', 'PATTERN',
    'PIN', 'PINS', 'SCALE', 'FORMAT', '[DATA]', '[END]',
}

_KNOWN_UNITS: set[str] = {
    'MV', 'V', 'KV', 'UV', 'NV',
    'UA', 'MA', 'A', 'NA', 'PA', 'FA',
    'MS', 'US', 'NS', 'PS', 'S',
    'HZ', 'KHZ', 'MHZ', 'GHZ',
    'OHM', 'OHMS', 'KOHM', 'MOHM', 'GOHM',
    'W', 'MW', 'UW', 'NW',
    'PF', 'NF', 'UF', 'F',
    'DB', 'DBM', 'LSB', 'BIT', 'BITS', 'BIN', 'HEX', 'DEC',
    'INT', 'CODE', 'P/F', 'COORD', 'PCT', '%', 'PPM', 'DEG', 'C',
    'V/V', 'V/US', 'MA/V', 'NONE', 'N/A',
}

_STD_HEADER_TOKENS: set[str] = {
    'SITE_NUM', 'SITE', 'SITE #', 'SITENUM', 'SITE_NO', 'SITENO', 'SITEN',
    'SOFT_BIN', 'SOFTBIN', 'SOFT_BIN_NUM', 'SBIN', 'S-BIN', 'SOFT BIN',
    'BIN', 'HBIN', 'HARD_BIN', 'HARD BIN',
    'X_COORD', 'Y_COORD', 'X_AXIS', 'Y_AXIS', 'X_COORDINATE', 'Y_COORDINATE',
    'PART_ID', 'PART ID', 'PASSFG', 'PASS_FAIL', 'T_TIME', 'TEST_TIME',
    'SERIAL', 'SERIAL #', 'SERIAL#', 'UNIT_ID', 'DIE_ID',
}


def _is_numeric_token(val: str) -> bool:
    """Return True if val parses as a finite float."""
    s = val.strip().strip('"')
    if not s:
        return False
    try:
        return math.isfinite(float(s))
    except ValueError:
        return False


def _is_int_like_token(val: str) -> bool:
    """Return True if val is an integer or float-formatted integer such as '1.0' or '-21.0'."""
    s = val.strip().strip('"')
    if not s:
        return False
    if s.lstrip('-').isdigit():
        return True
    try:
        v = float(s)
        return math.isfinite(v) and v.is_integer()
    except ValueError:
        return False


def _extract_limit_rows_from_lines(lines: list[str]) -> dict[str, Optional[list[str]]]:
    """Extract upper limit, lower limit, and unit rows from candidate metadata lines."""
    found: dict[str, Optional[list[str]]] = {'upper': None, 'lower': None, 'unit': None}
    all_limit_kws = {kw for kws in _LIMIT_ROW_KEYS.values() for kw in kws}
    for line in lines:
        parts = [p.strip().strip('"') for p in line.split(',')]
        kw_candidate = parts[0].upper() if parts else ''
        if not kw_candidate or kw_candidate not in all_limit_kws:
            for p in parts[1:6]:
                p_up = p.upper()
                if p_up in all_limit_kws:
                    kw_candidate = p_up
                    break
        for limit_type, keywords in _LIMIT_ROW_KEYS.items():
            if found[limit_type] is not None:
                continue
            if kw_candidate in keywords:
                found[limit_type] = parts
                break
    return found


def _is_non_header_spec_row(cols: list[str]) -> bool:
    """
    Return True if cols looks like a limit, unit, or numeric metadata row
    rather than a parameter column header row.
    """
    non_empty = [c for c in cols if c]
    if not non_empty:
        return True

    lead_upper = [c.upper() for c in cols[:8] if c]
    has_std_header = any(tok in _STD_HEADER_TOKENS for tok in lead_upper)

    first_tok = next((c.upper() for c in cols[:6] if c), '')
    if first_tok in _AUX_NON_HEADER_PREFIXES and not has_std_header:
        return True

    # Reject rows where >= 50% of non-empty cells are numeric (e.g. LimitU/LimitL/TestNo)
    num_numeric = sum(1 for c in non_empty if _is_numeric_token(c))
    if num_numeric / len(non_empty) >= 0.5:
        return True

    # Reject standalone unit rows while preserving split-header rows carrying SITE/BIN/COORD
    num_units = sum(1 for c in non_empty if c.upper() in _KNOWN_UNITS)
    if num_units / len(non_empty) >= 0.5 and not has_std_header:
        return True

    return False


def parse_density_fallback(filepath: str, tester: str = 'ENG') -> ParsedData:
    """
    Universal density fallback parser.
    Ensures that any tabular ENG data file can be parsed into valid parameter and data rows.
    """
    result = ParsedData(tester=tester)

    # 1. Read all non-empty lines
    try:
        if filepath.lower().endswith('.zip'):
            with zipfile.ZipFile(filepath, 'r') as zf:
                csv_members = [m for m in zf.namelist() if m.lower().endswith('.csv')]
                target_member = csv_members[0] if csv_members else zf.namelist()[0]
                with zf.open(target_member) as f:
                    raw_lines = [line.decode('utf-8-sig', errors='ignore').rstrip('\r\n') for line in f if line.decode('utf-8-sig', errors='ignore').strip()]
        else:
            with open(filepath, 'r', encoding='utf-8-sig', errors='ignore') as f:
                raw_lines = [line.rstrip('\r\n') for line in f if line.strip()]
    except Exception as e:
        result.error = f"Failed to read file: {e}"
        return result

    if not raw_lines:
        result.error = "File is empty"
        return result

    # 2. Compute column density across lines
    col_counts = [len(ln.split(',')) for ln in raw_lines]
    max_cols = max(col_counts) if col_counts else 0
    if max_cols < 2:
        result.error = "Insufficient columns found in file"
        return result

    # 3. Locate data start row using column density and numeric validation
    data_start_row = -1
    threshold_col = max(max_cols // 4, 1)

    for i, line in enumerate(raw_lines):
        cols = [c.strip().strip('"') for c in line.split(',')]
        if len(cols) < threshold_col:
            continue
        c0 = cols[0]
        # Skip explicit limit/unit/spec rows and bracketed section markers
        c0_up = c0.upper()
        if c0_up in _AUX_NON_HEADER_PREFIXES or (c0.startswith('[') and c0.endswith(']')):
            continue
        # Check if first/second column is integer, or float-formatted integer (e.g. pandas-exported '1.0')
        is_int_start = c0.lstrip('-').isdigit() or (len(cols) > 1 and cols[1].lstrip('-').isdigit())
        is_float_int_start = _is_int_like_token(c0) or (not c0 and len(cols) > 1 and _is_int_like_token(cols[1]))
        if is_int_start or is_float_int_start:
            num_numeric = 0
            for val in cols[:min(len(cols), 25)]:
                if _is_numeric_token(val):
                    num_numeric += 1
            if num_numeric >= min(len(cols), 3):
                data_start_row = i
                break

    # Secondary heuristic if first check didn't locate
    if data_start_row == -1:
        for i, line in enumerate(raw_lines):
            cols = [c.strip().strip('"') for c in line.split(',')]
            if cols and cols[0].upper() in _AUX_NON_HEADER_PREFIXES:
                continue
            num_numeric = sum(1 for c in cols if _is_numeric_token(c))
            if num_numeric >= max_cols * 0.3 and num_numeric >= 2:
                data_start_row = i
                break

    if data_start_row == -1 or data_start_row >= len(raw_lines):
        result.error = "Could not locate data start row using density analysis"
        return result

    header_lines = raw_lines[:data_start_row]
    data_lines = raw_lines[data_start_row:]

    # 4. Extract metadata from header lines (Program, Lot, Wafer, Date, Tester)
    meta_keys = {
        'program': ['[TestProgram]', 'Program:', 'Test program,', 'Test Name,', 'Program Name :', 'Program Name:', 'Program Name'],
        'lot_id': ['[LotID]', 'LOT_ID:', 'Lot Id:', 'LotID:', 'Lot Number :', 'Lot Number:', 'Lot Number', 'Datalog for Lot Number,'],
        'wafer_id': ['[WaferNo]', 'WAFER_ID:', 'Wafer No:', 'WaferNo:', 'Wafer Number :', 'Wafer Number:', 'Datalog for SubLot Number,'],
        'handler': ['[HandlerID]', 'Handler:', 'Handler/Prober ID,'],
        'test_date_raw': ['[TestDate]', 'Date:', 'TestDate:', '测试日期:', '测试日期', 'Start DATE :', 'Start DATE:', 'Start Date:'],
        'beginning_time': ['[Beginning Time]', 'Beginning Time:', 'BeginningTime:', 'Beginning:', 'Beginning', 'Start TIME :', 'Start TIME:', 'Start Time:'],
        'ending_time': ['[Ending Time]', 'Ending Time:', 'EndingTime:'],
        'tester_id': ['[TesterID]', 'Tester ID:', 'Tester Name :', 'Tester Name:', 'Data collected on station,'],
        'total_testing_time': ['Total Testing Time:', 'Total Testing Time', '[Total Testing Time]'],
        'idle_time': ['Idle Time:', 'Idle Time', '[Idle Time]'],
    }

    meta: dict[str, Optional[str]] = {k: None for k in meta_keys}
    for line in header_lines:
        parts = [p.strip() for p in line.split(',')]
        c0 = parts[0] if parts else ''
        c0_norm = re.sub(r'\s+', ' ', c0)
        c1 = parts[1] if len(parts) > 1 else ''

        for field, key_variants in meta_keys.items():
            if meta[field] is not None:
                continue
            for kv in key_variants:
                kv_clean = re.sub(r'\s+', ' ', kv.rstrip(','))
                if kv_clean.upper() in c0_norm.upper():
                    val = c1
                    if not val:
                        idx = c0_norm.upper().find(kv_clean.upper())
                        rem = c0_norm[idx + len(kv_clean):].strip()
                        if rem.startswith(':'):
                            rem = rem[1:].strip()
                        if rem:
                            val = rem
                        else:
                            pos = line.find(':')
                            if pos > 0:
                                val = line[pos + 1:].split(',')[0].strip()
                    if val:
                        if field == 'program':
                            val = re.split(r'[/\\]', val)[-1].strip()
                        elif field == 'handler':
                            val = re.sub(r'\.(dll|cfg)$', '', val, flags=re.IGNORECASE).strip()
                        meta[field] = val
                        break

    # 5. Extract test_date
    _test_date_str = None
    if meta.get('beginning_time'):
        _test_date_str = parse_datetime_str(meta['beginning_time'])
    if not _test_date_str and meta.get('test_date_raw'):
        _test_date_str = parse_datetime_str(meta['test_date_raw'])
    if not _test_date_str:
        _test_date_str = _extract_date_from_filename(filepath)

    result.program = meta.get('program')
    result.lot_id = meta.get('lot_id')
    result.wafer_id = meta.get('wafer_id')
    result.handler = meta.get('handler')
    result.beginning_time = meta.get('beginning_time')
    result.ending_time = meta.get('ending_time')
    result.test_date = _test_date_str
    from app.services.parsers.acco_parser import parse_duration_to_hours
    result.total_testing_time = parse_duration_to_hours(meta.get('total_testing_time'))
    result.idle_time = parse_duration_to_hours(meta.get('idle_time'))

    # Filename fallback for program/lot
    filename_base = os.path.splitext(os.path.basename(filepath))[0]
    if not result.lot_id:
        tokens = re.split(r'[_\-\s]+', filename_base)
        for tok in tokens:
            if len(tok) >= 4 and not tok.isdigit() and tok.upper() not in ('ENG', 'DATA', 'LOG', 'CSV', 'TEST', 'AFTER', 'LOOP', 'TIMES'):
                result.lot_id = tok
                break
        if not result.lot_id:
            result.lot_id = filename_base

    if not result.program:
        if '_' in filename_base:
            result.program = filename_base.split('_')[0]
        else:
            result.program = result.lot_id or 'ENG_PROGRAM'

    # Additive fallback: extract wafer_id from filename when header WaferNo is empty
    if not result.wafer_id:
        cv = resolve_lot_wafer(os.path.basename(filepath), result.lot_id, None, strict_lot_id=False)
        if cv.get('wafer_id'):
            result.wafer_id = cv['wafer_id']

    # Extract SBin definitions from header summary lines when available
    _sbin_re = re.compile(
        r'SBin\[(\d+)\][\s,]+(.*?)(?:[\s,]+\d+[\s,]+[\d.]+%[\s,]*\d*)',
        re.IGNORECASE,
    )
    for line in header_lines:
        m = _sbin_re.search(line.strip())
        if m:
            result.bin_definitions[int(m.group(1))] = {
                'name': m.group(2).strip() or None,
                'hard_bin': None,
            }

    # 6. Locate best parameter column header line
    best_header_idx = -1
    best_header_cols = []
    fallback_header_idx = -1
    fallback_header_cols = []

    # Scan backwards from data_start_row, skipping limit/unit/numeric metadata rows
    min_non_empty = max(2, int(max_cols * 0.25))
    for i in range(len(header_lines) - 1, -1, -1):
        cols = [c.strip().strip('"') for c in header_lines[i].split(',')]
        non_empty = sum(1 for c in cols if c)
        if non_empty < min_non_empty:
            continue
        if _is_non_header_spec_row(cols):
            continue

        lead_upper = [c.upper() for c in cols[:8] if c]
        has_std_header = any(tok in _STD_HEADER_TOKENS for tok in lead_upper)
        if has_std_header:
            best_header_idx = i
            best_header_cols = cols
            break
        if fallback_header_idx == -1:
            fallback_header_idx = i
            fallback_header_cols = cols
        elif fallback_header_idx - i > 6:
            # Stop searching far above the first plausible text header if no std tokens found
            break

    if best_header_idx == -1 and fallback_header_idx != -1:
        best_header_idx = fallback_header_idx
        best_header_cols = fallback_header_cols

    unit_row_extracted = None
    # Merge split parameter name & unit row if applicable (e.g. VG34 format)
    if best_header_idx > 0:
        prev_cols = [c.strip().strip('"') for c in header_lines[best_header_idx - 1].split(',')]
        sample_units = [c for c in best_header_cols[4:20] if c]
        is_unit_row = (
            len(sample_units) >= 3
            and sum(1 for c in sample_units if c.upper() in _KNOWN_UNITS) >= max(3, int(len(sample_units) * 0.5))
        )
        if is_unit_row and sum(1 for c in prev_cols[4:20] if c) >= 3 and not _is_non_header_spec_row(prev_cols):
            unit_row_extracted = list(best_header_cols)
            merged = list(best_header_cols)
            if len(prev_cols) > len(merged):
                merged.extend([''] * (len(prev_cols) - len(merged)))
            for j in range(len(prev_cols)):
                if prev_cols[j]:
                    merged[j] = prev_cols[j]
            best_header_cols = merged
            if not best_header_cols[0] and len(best_header_cols) > 1 and best_header_cols[1].upper() in ('X_AXIS', 'X_COORD', 'X'):
                best_header_cols[0] = 'SITE_NUM'

    # Strip trailing empty header cells caused by trailing commas
    while best_header_cols and not best_header_cols[-1].strip():
        best_header_cols.pop()

    # If no header line found, generate Param_1, Param_2...
    if not best_header_cols:
        best_header_cols = [f"Param_{j+1}" for j in range(max_cols)]

    # Clean and deduplicate column names, tracking synthetic placeholder columns
    clean_cols = []
    synthetic_cols: set[str] = set()
    seen = {}
    for j, c in enumerate(best_header_cols):
        raw_name = c.strip().strip('"') if c else ''
        is_synthetic = not raw_name
        name = raw_name if raw_name else f"Col_{j+1}"
        if name in seen:
            seen[name] += 1
            name = f"{name}_{seen[name]}"
        else:
            seen[name] = 0
        clean_cols.append(name)
        if is_synthetic:
            synthetic_cols.add(name)

    # 7. Extract limit rows between header and data rows (fallback to above header)
    found_limits: dict[str, Optional[list[str]]] = {'upper': None, 'lower': None, 'unit': None}
    if best_header_idx >= 0:
        between_lines = [
            ln for ln in raw_lines[best_header_idx + 1: data_start_row]
            if any(c.strip() for c in ln.split(','))
        ]
        found_limits = _extract_limit_rows_from_lines(between_lines)
        if not any(found_limits.values()) and best_header_idx > 0:
            above_lines = [
                ln for ln in raw_lines[:best_header_idx]
                if any(c.strip() for c in ln.split(','))
            ]
            found_limits = _extract_limit_rows_from_lines(above_lines)

    if unit_row_extracted and not found_limits['unit']:
        found_limits['unit'] = unit_row_extracted

    # 8. Load data into DataFrame safely across ragged row widths
    valid_data_lines = [ln for ln in data_lines if any(c.strip() for c in ln.split(','))]
    if not valid_data_lines:
        result.error = "No valid data rows found"
        return result

    data_max_cols = max(len(ln.split(',')) for ln in valid_data_lines)
    target_cols = max(len(clean_cols), data_max_cols)
    while len(clean_cols) < target_cols:
        synth_name = f"Col_{len(clean_cols)+1}"
        clean_cols.append(synth_name)
        synthetic_cols.add(synth_name)

    df = pd.read_csv(
        io.StringIO('\n'.join(valid_data_lines)),
        header=None,
        names=list(range(target_cols)),
        index_col=False,
        dtype=str,
        on_bad_lines='skip',
    )

    # Align columns and record original header index map before any renames
    df.columns = clean_cols[:df.shape[1]]
    col_idx_map = {name: idx for idx, name in enumerate(clean_cols)}

    # Drop completely empty synthetic columns (e.g. from trailing commas on data rows)
    empty_synth_cols = [
        c for c in list(df.columns)
        if c in synthetic_cols and df[c].dropna().astype(str).str.strip().eq('').all()
    ]
    if empty_synth_cols:
        df.drop(columns=empty_synth_cols, inplace=True)

    # 9. Ensure standard columns (SITE_NUM, SOFT_BIN, X_COORD, Y_COORD, SERIES)
    col_upper_map = {c.upper(): c for c in df.columns}

    # SITE_NUM
    site_col = None
    for alias in ['SITE_NUM', 'SITE', 'SITE #', 'SITENUM', 'SITE_NO', 'SITENO', 'SITEN']:
        if alias in col_upper_map:
            site_col = col_upper_map[alias]
            break
    if site_col and site_col != 'SITE_NUM':
        df.rename(columns={site_col: 'SITE_NUM'}, inplace=True)
    elif not site_col:
        # Only infer SITE_NUM from col 0 when col 0 is unnamed/index-like and strictly integer 1..128
        try:
            col0_name = str(df.columns[0]).strip().upper()
            col0_vals = pd.to_numeric(df.iloc[:, 0], errors='coerce')
            is_int_site = (
                col0_vals.notna().all()
                and (col0_vals % 1 == 0).all()
                and col0_vals.min() >= 1
                and col0_vals.max() <= 128
            )
            if is_int_site and (col0_name in ('COL_1', 'PARAM_1', 'NO', 'NUM', '#', 'INDEX') or col0_name == ''):
                df.rename(columns={df.columns[0]: 'SITE_NUM'}, inplace=True)
            else:
                df.insert(0, 'SITE_NUM', 1)
        except Exception:
            df.insert(0, 'SITE_NUM', 1)

    # SOFT_BIN
    bin_col = None
    for alias in ['SOFT_BIN', 'SOFTBIN', 'SOFT_BIN_NUM', 'BIN', 'SBIN', 'S-BIN', 'SOFT BIN', 'HBIN', 'HARD_BIN']:
        if alias in col_upper_map:
            bin_col = col_upper_map[alias]
            break
    if bin_col and bin_col != 'SOFT_BIN':
        df.rename(columns={bin_col: 'SOFT_BIN'}, inplace=True)
    elif not bin_col:
        df.insert(1, 'SOFT_BIN', 1)

    # SERIES (PART_ID / SERIAL)
    for alias in ['SERIES', 'PART_ID', 'PART ID', 'SERIAL', 'SERIAL #', 'SERIAL#', 'PART_NO']:
        if alias in col_upper_map and col_upper_map[alias] in df.columns:
            if col_upper_map[alias] != 'SERIES':
                df.rename(columns={col_upper_map[alias]: 'SERIES'}, inplace=True)
            break
    if 'SERIES' in df.columns:
        df['SERIES'] = df['SERIES'].astype(str).str.strip().str.replace(r'^(-?\d+)\.0+$', r'\1', regex=True)

    # X_COORD, Y_COORD
    for alias in ['X_COORD', 'X_AXIS', 'X_COORDINATE', 'X_POS', 'X', 'DIE_X', 'DIEX']:
        if alias in col_upper_map and col_upper_map[alias] in df.columns:
            if col_upper_map[alias] != 'X_COORD':
                df.rename(columns={col_upper_map[alias]: 'X_COORD'}, inplace=True)
            break
    for alias in ['Y_COORD', 'Y_AXIS', 'Y_COORDINATE', 'Y_POS', 'Y', 'DIE_Y', 'DIEY']:
        if alias in col_upper_map and col_upper_map[alias] in df.columns:
            if col_upper_map[alias] != 'Y_COORD':
                df.rename(columns={col_upper_map[alias]: 'Y_COORD'}, inplace=True)
            break

    # Convert SITE_NUM and SOFT_BIN to int
    df['SITE_NUM'] = pd.to_numeric(df['SITE_NUM'], errors='coerce').fillna(1).astype(int)
    df['SOFT_BIN'] = pd.to_numeric(df['SOFT_BIN'], errors='coerce').fillna(1).astype(int)

    # Validate wafer coordinates (exclude (0, 0) and out-of-range sentinels such as -32768)
    has_coords = False
    if 'X_COORD' in df.columns and 'Y_COORD' in df.columns:
        df['X_COORD'] = pd.to_numeric(df['X_COORD'], errors='coerce')
        df['Y_COORD'] = pd.to_numeric(df['Y_COORD'], errors='coerce')
        valid_coord_mask = (
            df['X_COORD'].notna()
            & (df['X_COORD'].abs() <= 999)
            & (
                (df['X_COORD'] != 0)
                | (df['Y_COORD'].notna() & (df['Y_COORD'] != 0) & (df['Y_COORD'].abs() <= 999))
            )
        )
        has_coords = bool(valid_coord_mask.any())
        if has_coords:
            df = df[df['X_COORD'].abs() <= 999].reset_index(drop=True)

    # Convert numeric parameters to float in bulk to avoid DataFrame fragmentation
    reserved_cols = {
        'SITE_NUM', 'SOFT_BIN', 'HARD_BIN', 'X_COORD', 'Y_COORD',
        'PASSFG', 'PASS_FAIL', 'T_TIME', 'TEST_TIME', 'TEST_NUM',
        'PART_ID', 'SERIAL', 'SERIES',
    }
    param_names = []
    ul_row = found_limits['upper']
    ll_row = found_limits['lower']
    unit_row = found_limits['unit']

    for col in df.columns:
        if col in reserved_cols or col.upper() in reserved_cols:
            continue
        col_idx = col_idx_map.get(col, -1)
        # Skip leading metadata TIME column (e.g. die test time in ms) when it carries no limits or units
        if col.upper() == 'TIME' and 0 <= col_idx < 8:
            has_unit = bool(unit_row and col_idx < len(unit_row) and unit_row[col_idx].strip())
            has_ul = bool(ul_row and col_idx < len(ul_row) and ul_row[col_idx].strip())
            has_ll = bool(ll_row and col_idx < len(ll_row) and ll_row[col_idx].strip())
            if not (has_unit or has_ul or has_ll):
                continue
        param_names.append(col)
        if col_idx >= 0:
            if unit_row and col_idx < len(unit_row):
                result.param_units[col] = unit_row[col_idx].strip()
            if ul_row and col_idx < len(ul_row) and ul_row[col_idx].strip():
                try:
                    result.param_ul[col] = float(ul_row[col_idx].strip())
                except (ValueError, TypeError):
                    pass
            if ll_row and col_idx < len(ll_row) and ll_row[col_idx].strip():
                try:
                    result.param_ll[col] = float(ll_row[col_idx].strip())
                except (ValueError, TypeError):
                    pass

    if param_names:
        df[param_names] = df[param_names].apply(pd.to_numeric, errors='coerce')

    # Assemble clean final columns consistent with dedicated parsers
    final_cols = []
    if 'SERIES' in df.columns:
        final_cols.append('SERIES')
    final_cols += ['SITE_NUM', 'SOFT_BIN']
    if has_coords:
        final_cols += ['X_COORD', 'Y_COORD']
    final_cols += param_names

    result.test_stage = detect_test_stage(os.path.basename(filepath), has_coords)
    result.param_names = param_names
    result.data = df[final_cols]
    result.error = None
    print(f"[density_fallback] Successfully parsed {filepath}: shape={result.data.shape}, params={len(param_names)}, stage={result.test_stage}")
    return result
