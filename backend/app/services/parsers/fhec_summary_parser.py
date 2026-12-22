import os
import re
from datetime import datetime
from typing import Optional

import openpyxl
from sqlalchemy.orm import Session

from app.models.lot import Lot, DataSource, ProcessStatus
from app.models.bin_summary import BinSummary
from app.services.parsers.identity import normalize_lot_id, normalize_wafer_id

# Canonical FHEC summary INFO sheet header prefix (shared by all FHEC products).
FHEC_INFO_HEADER_PREFIX = [
    "Product ID", "Lot ID", "Wafer ID", "Process",
    "Fail Die", "Pass Die", "Total Die", "Yield",
]


def is_fhec_summary(filepath: str) -> bool:
    """
    Detect whether an XLS/XLSX file is an FHEC CP summary report.

    FHEC common structure traits:
    1. First sheet is named 'INFO'.
    2. INFO header row starts with Product ID / Lot ID / Wafer ID / Process /
       Fail Die / Pass Die / Total Die / Yield.
    """
    try:
        if filepath.lower().endswith('.xls'):
            import xlrd
            wb = xlrd.open_workbook(filepath, on_demand=True)
            names = wb.sheet_names()
            if not names or names[0] != "INFO":
                return False
            sh = wb.sheet_by_index(0)
            first_row = [str(sh.cell_value(0, c)).strip() for c in range(min(8, sh.ncols))]
            return first_row[:8] == FHEC_INFO_HEADER_PREFIX

        # XLSX fast path: read_only mode
        wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
        try:
            if wb.sheetnames and wb.sheetnames[0] == "INFO":
                for row in wb.worksheets[0].iter_rows(max_row=1, values_only=True):
                    return _is_fhec_header([list(row)])
            return False
        finally:
            wb.close()
    except Exception:
        pass
    try:
        # Full-load fallback: some FHEC files carry broken dimension metadata
        # that makes read_only iteration return only the first column.
        wb = openpyxl.load_workbook(filepath, read_only=False, data_only=True)
        try:
            if not wb.sheetnames or wb.sheetnames[0] != "INFO":
                return False
            sh = wb.worksheets[0]
            header = []
            for c in range(1, 9):
                v = sh.cell(1, c).value
                header.append(str(v).strip() if v is not None else "")
            return header == FHEC_INFO_HEADER_PREFIX
        finally:
            wb.close()
    except Exception:
        return False


def _header_of(rows) -> list:
    if not rows:
        return []
    return [str(x).strip() if x is not None else "" for x in rows[0]]


def _is_fhec_header(rows) -> bool:
    return _header_of(rows)[:8] == FHEC_INFO_HEADER_PREFIX


def _load_fhec_workbook(filepath: str):
    """
    Load an XLSX workbook for FHEC parsing. Returns (workbook, info_rows).

    Prefers read_only mode for memory efficiency. Some FHEC files carry
    broken dimension metadata that truncates read_only iteration to the
    first column only; in that case fall back to a full load.
    Raises ValueError when the file is not an FHEC summary.
    """
    wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
    try:
        if not wb.sheetnames or wb.sheetnames[0] != "INFO":
            raise ValueError("First sheet is not 'INFO': not an FHEC summary file")
        info_rows = [list(r) for r in wb["INFO"].iter_rows(values_only=True)]
        if _is_fhec_header(info_rows):
            return wb, info_rows
    except ValueError:
        try:
            wb.close()
        except Exception:
            pass
        raise
    except Exception:
        # Unexpected read failure: retry below with a full load
        try:
            wb.close()
        except Exception:
            pass
        wb = openpyxl.load_workbook(filepath, read_only=False, data_only=True)
        info_rows = [list(r) for r in wb["INFO"].iter_rows(values_only=True)]
        if _is_fhec_header(info_rows):
            return wb, info_rows
        try:
            wb.close()
        except Exception:
            pass
        raise ValueError("INFO sheet header does not match the FHEC summary format")

    # Header mismatch under read_only mode: retry with a full load to rule out
    # truncated iteration caused by broken dimension metadata.
    try:
        wb.close()
    except Exception:
        pass
    wb = openpyxl.load_workbook(filepath, read_only=False, data_only=True)
    info_rows = [list(r) for r in wb["INFO"].iter_rows(values_only=True)]
    if not _is_fhec_header(info_rows):
        try:
            wb.close()
        except Exception:
            pass
        raise ValueError("INFO sheet header does not match the FHEC summary format")
    return wb, info_rows


def _parse_percent(value) -> Optional[float]:
    """Parse FHEC percent strings like '99.05600(%)' / '96.4356%' into a 0-1 ratio."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        val = float(value)
    else:
        s = str(value).strip()
        if not s:
            return None
        s = s.replace("(", "").replace(")", "").replace("%", "").strip()
        try:
            val = float(s)
        except ValueError:
            return None
    if val > 1.0:
        val = val / 100.0
    return round(val, 4)


def _parse_int(value) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(float(str(value).strip()))
    except (ValueError, TypeError):
        return None


def _parse_datetime(value) -> Optional[datetime]:
    """Parse FHEC datetimes like '3/21/2026 6:05:48 PM' (also accepts datetime cells)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    s = str(value).strip()
    if not s:
        return None
    for fmt in ("%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %I:%M %p",
                "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    try:
        from app.services.parsers.summary_parser import parse_summary_datetime
        return parse_summary_datetime(s)
    except Exception:
        return None


def _parse_duration_seconds(value) -> Optional[float]:
    """Parse duration strings like '1:32:59' (h:mm:ss) into seconds."""
    if value is None:
        return None
    s = str(value).strip()
    parts = s.split(":")
    if len(parts) != 3:
        return None
    try:
        h, m, sec = (float(p) for p in parts)
    except ValueError:
        return None
    return round(h * 3600 + m * 60 + sec, 2)


def _find_wafer_bin_counts(wb, wafer_raw: str) -> dict:
    """
    Extract SBin counts from the per-wafer sheet of an FHEC summary.

    The wafer sheet contains a bin table with header 'Bin Code / Bin Define /
    Bin Total / Bin Percent', SBin rows, and a final 'Total & Yield' row.
    Returns {bin_number: count}.
    """
    target_sheet = None
    for sn in wb.sheetnames:
        if sn == wafer_raw:
            target_sheet = sn
            break
    if target_sheet is None:
        return {}

    bin_counts = {}
    sh = wb[target_sheet]
    in_bin_table = False
    for row in sh.iter_rows(values_only=True):
        first = str(row[0]).strip() if row and row[0] is not None else ""
        if not in_bin_table:
            if first == "Bin Code":
                in_bin_table = True
            continue
        if not first:
            continue
        if first.lower().startswith("total"):
            break
        m = re.match(r"^SBin(\d+)$", first, re.IGNORECASE)
        if m and len(row) >= 3 and row[2] is not None:
            bin_no = int(m.group(1))
            count = _parse_int(row[2])
            if count is not None:
                bin_counts[bin_no] = count
    return bin_counts


def parse_and_save_fhec_summary(
    filepath: str,
    db: Session,
    user_id: int = None,
    osat_name: str = "FHEC",
) -> list:
    """
    Parse an FHEC XLS/XLSX CP summary report and save one Lot per wafer.

    Layout:
    - Sheet 'INFO': one row per wafer (last row is the lot total with empty
      Wafer ID and must be skipped).
    - One sheet per wafer (named after the Wafer ID) with an Item/Content
      header block and an SBin bin table.
    """
    filename = os.path.basename(filepath)
    wb, info_rows = _load_fhec_workbook(filepath)
    try:
        if not info_rows:
            raise ValueError("Empty INFO sheet in FHEC summary file")

        header = [str(x).strip() if x is not None else "" for x in info_rows[0]]
        if header[:8] != FHEC_INFO_HEADER_PREFIX:
            raise ValueError("INFO sheet header does not match the FHEC summary format")

        col = {}
        for idx, name in enumerate(header):
            if name and name not in col:
                col[name] = idx

        def cell(row, name):
            idx = col.get(name)
            if idx is None or idx >= len(row):
                return None
            return row[idx]

        created_lots = []
        skipped = 0

        for row in info_rows[1:]:
            wafer_raw = cell(row, "Wafer ID")
            wafer_raw = str(wafer_raw).strip() if wafer_raw is not None else ""
            if not wafer_raw:
                # Lot total / summary row has an empty Wafer ID
                skipped += 1
                continue

            lot_raw = str(cell(row, "Lot ID") or "").strip()
            product_name = str(cell(row, "Product ID") or "").strip() or None
            pass_count = _parse_int(cell(row, "Pass Die"))
            fail_count = _parse_int(cell(row, "Fail Die"))
            total_die = _parse_int(cell(row, "Total Die"))
            yield_rate = _parse_percent(cell(row, "Yield"))
            start_time = _parse_datetime(cell(row, "Start Time"))
            end_time = _parse_datetime(cell(row, "End Time"))
            duration_sec = _parse_duration_seconds(cell(row, "Test Time"))
            program = str(cell(row, "Test Program") or "").strip() or None
            tester = str(cell(row, "Tester ID") or "").strip() or None
            probecard = str(cell(row, "Probe Card ID") or "").strip() or None

            bin_counts = _find_wafer_bin_counts(wb, wafer_raw)

            # Device name rule: the FHEC Product ID is the OSAT-internal code
            # (e.g. IM004AC) which is hard to read. Use the Test Program prefix
            # (part before the first '_') as our device name, e.g. program
            # 'HL5095KCWL01F_103GX_A00_V08' -> device 'HL5095KCWL01F'.
            if program:
                device_name = program.split("_", 1)[0].strip() or product_name
            else:
                device_name = product_name

            lot_id = normalize_lot_id(lot_raw) or lot_raw
            wafer_id = normalize_wafer_id(wafer_raw) or wafer_raw

            if total_die is None:
                total_die = sum(bin_counts.values()) if bin_counts else (pass_count or 0)
            if yield_rate is None and total_die:
                yield_rate = round(pass_count / total_die, 4) if pass_count is not None else None

            # De-duplicate against previously imported lots of the same wafer
            existing_lot = db.query(Lot).filter(
                Lot.lot_id == lot_id,
                Lot.wafer_id == wafer_id,
                Lot.data_type == 'CP_Yield',
                Lot.status != 'deleted'
            ).first()

            saved_storage_path = filepath
            if existing_lot and existing_lot.storage_path and not existing_lot.storage_path.startswith('/tmp'):
                saved_storage_path = existing_lot.storage_path
            elif filepath.startswith('/tmp'):
                zip_candidate = f"/app/uploads/Summary/{filename}.zip"
                if os.path.exists(zip_candidate):
                    saved_storage_path = zip_candidate

            if existing_lot:
                print(f"[fhec_summary_parser] Overwriting existing lot id={existing_lot.id} "
                      f"for {lot_id}/{wafer_id}")
                db.query(BinSummary).filter(BinSummary.lot_id == existing_lot.id).delete(
                    synchronize_session=False)
                db.delete(existing_lot)
                db.commit()

            lot = Lot(
                filename=filename,
                storage_path=saved_storage_path,
                file_size=os.path.getsize(filepath),
                status=ProcessStatus.processed,
                data_source=DataSource.manual if user_id else DataSource.ftp,
                storage_type='local',
                upload_date=datetime.now(),
                user_id=user_id,
                product_name=device_name,
                osat_product_name=product_name,
                lot_id=lot_id,
                wafer_id=wafer_id,
                data_type='CP_Yield',
                test_stage='CP_Yield',
                test_machine=tester,
                mp_tester=tester,
                probecard=probecard,
                program=program,
                die_count=total_die,
                pass_count=pass_count,
                fail_count=fail_count,
                total_testing_time=duration_sec,
                yield_rate=yield_rate,
                osat_name=osat_name,
                test_date=end_time or start_time,
                beginning_time=start_time,
                ending_time=end_time,
            )
            db.add(lot)
            db.flush()

            for sbin_idx in range(1, 131):
                count = bin_counts.get(sbin_idx, 0)
                percentage = (count / total_die) * 100.0 if total_die else 0.0
                db.add(BinSummary(
                    lot_id=lot.id,
                    bin_number=sbin_idx,
                    bin_name=f"Sbin{sbin_idx}",
                    site=0,
                    count=count,
                    percentage=percentage,
                    data_range="final",
                ))

            db.commit()
            created_lots.append(lot)

        print(f"[fhec_summary_parser] Parsed {filename}: created {len(created_lots)} "
              f"wafer lots, skipped {skipped} total row(s)")
        return created_lots
    finally:
        wb.close()
