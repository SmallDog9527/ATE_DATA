import csv
import os
import re
from datetime import datetime
from sqlalchemy.orm import Session
from app.models.lot import Lot, DataSource, ProcessStatus
from app.models.bin_summary import BinSummary
from app.services.parsers.identity import normalize_lot_id, normalize_wafer_id


def is_okins_summary(filepath: str) -> bool:
    """
    Check whether a CSV file matches the OKINS per-wafer summary format.

    Expected header layout:
    DEVICE,LOT,TOT,1:PASS,BIN(%),<N:BINNAME>,BIN(%),<N:BINNAME>,BIN(%),...
    """
    try:
        with open(filepath, 'r', encoding='utf-8-sig', errors='ignore', newline='') as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if not header:
                return False
            cells = [str(c).strip() for c in header]
            if len(cells) < 5:
                return False
            lowered = [c.lower() for c in cells]
            if not (lowered[0] == 'device' and lowered[1] == 'lot' and lowered[2] == 'tot'):
                return False
            if '1:pass' not in lowered:
                return False
            bin_pct_cnt = sum(1 for c in lowered if c == 'bin(%)')
            bin_col_cnt = sum(1 for c in cells if re.match(r'^\d+:', c))
            return bin_pct_cnt >= 1 and bin_col_cnt >= 2
    except Exception:
        return False


def _safe_int(val):
    """Convert a raw cell value to int; return None when not a number."""
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        return int(round(float(s)))
    except (ValueError, TypeError):
        return None


def parse_and_save_okins_summary(
    filepath: str,
    db: Session,
    user_id: int = None,
    osat_name: str = "Okins",
    from_ftp: bool = False,
    remote_path: str = None,
) -> list:
    """
    Parse an OKINS per-wafer Summary CSV and upsert wafer-level CP_Yield lots.

    File layout:
    - One row per wafer; the LOT column carries '<lot>-<wafer>' (e.g. KF25345-01).
    - TOT = tested die count, 1:PASS = pass count, BIN(%) = pass ratio.
    - Remaining columns come in pairs: '<bin_no>:<bin_name>' count + 'BIN(%)' ratio.

    Upsert key: (lot_id, wafer_id, data_type='CP_Yield'). Existing records are
    updated in place so repeated FTP fetches never duplicate lots.
    """
    filename = os.path.basename(filepath)
    print(f"[okins_summary_parser] Parsing file: {filename}")

    with open(filepath, 'r', encoding='utf-8-sig', errors='ignore', newline='') as f:
        rows = list(csv.reader(f))

    if not rows:
        raise ValueError("Empty OKINS summary file")

    header = [str(c).strip() for c in rows[0]]
    lowered = [c.lower() for c in header]

    col = {}
    for idx, name in enumerate(lowered):
        if name and name not in col:
            col[name] = idx

    for required in ('device', 'lot', 'tot', '1:pass'):
        if required not in col:
            raise ValueError(f"Missing required column '{required.upper()}' in OKINS summary header")

    # Map bin number -> (column index, bin label)
    bin_cols = {}
    for idx, name in enumerate(header):
        m = re.match(r'^(\d+):(.+)$', name)
        if m:
            bin_no = int(m.group(1))
            if 1 <= bin_no <= 200 and bin_no not in bin_cols:
                bin_cols[bin_no] = (idx, m.group(2).strip())

    if 1 not in bin_cols:
        raise ValueError("OKINS summary header has no '1:PASS' bin column")

    fallback_dt = None
    try:
        fallback_dt = datetime.fromtimestamp(os.path.getmtime(filepath))
    except Exception:
        fallback_dt = datetime.now()

    created_lots = []
    raw_wafer_cache = {}

    for row in rows[1:]:
        if not row or not any(str(c).strip() for c in row):
            continue

        def _cell(key):
            idx = col.get(key)
            if idx is None or idx >= len(row):
                return None
            v = str(row[idx]).strip()
            return v if v else None

        raw_lot = _cell('lot')
        if not raw_lot:
            continue
        raw_lot = raw_lot.upper()

        # LOT column carries '<lot>-<wafer>' (e.g. KF25345-01)
        if '-' in raw_lot:
            lot_part, wafer_part = raw_lot.split('-', 1)
        else:
            lot_part, wafer_part = raw_lot, None

        lot_id = normalize_lot_id(lot_part) or lot_part
        wafer_id = normalize_wafer_id(wafer_part) if wafer_part else None
        if not wafer_id and wafer_part:
            wafer_id = wafer_part

        device_name = _cell('device')

        total_die = _safe_int(_cell('tot'))
        if total_die is None or total_die <= 0:
            continue

        pass_count = _safe_int(_cell('1:pass'))
        if pass_count is None:
            pass_count = 0
        fail_count = max(total_die - pass_count, 0)
        yield_rate = round(pass_count / total_die, 4) if total_die > 0 else 0.0

        # Bin counts from the '<N:NAME>' columns
        bin_counts = {}
        for bin_no, (idx, _label) in bin_cols.items():
            raw_val = row[idx].strip() if idx < len(row) else ''
            cnt = _safe_int(raw_val)
            bin_counts[bin_no] = cnt if cnt is not None else 0

        # Enrich program / tester / timestamps from existing raw data lots
        cache_key = (lot_id, wafer_id)
        if cache_key not in raw_wafer_cache:
            raw_w = (
                db.query(
                    Lot.program,
                    Lot.mp_tester,
                    Lot.test_machine,
                    Lot.beginning_time,
                    Lot.ending_time,
                    Lot.test_date,
                )
                .filter(
                    Lot.lot_id == lot_id,
                    Lot.wafer_id == wafer_id,
                    Lot.data_type != 'CP_Yield',
                    Lot.status != 'deleted',
                )
                .order_by(Lot.id.desc())
                .first()
            )
            raw_wafer_cache[cache_key] = raw_w
        raw_w = raw_wafer_cache[cache_key]

        program = raw_w.program if raw_w else None
        mp_tester = None
        if raw_w:
            mp_tester = raw_w.mp_tester or raw_w.test_machine
        test_start = None
        test_finish = None
        if raw_w:
            test_start = raw_w.beginning_time or raw_w.test_date
            test_finish = raw_w.ending_time or test_start
        eff_start = test_start or fallback_dt
        eff_finish = test_finish or test_start or fallback_dt

        product_name = device_name
        if not product_name:
            # Fallback: strip the FTP log-id prefix, then take the first token
            base = re.sub(r'^\d{5,}_', '', filename)
            product_name = base.split('_')[0] if '_' in base else None

        existing_lot = (
            db.query(Lot)
            .filter(
                Lot.lot_id == lot_id,
                Lot.wafer_id == wafer_id,
                Lot.data_type == 'CP_Yield',
                Lot.status != 'deleted',
            )
            .first()
        )

        if existing_lot:
            existing_lot.filename = filename
            existing_lot.storage_path = filepath
            existing_lot.file_size = os.path.getsize(filepath)
            existing_lot.status = ProcessStatus.processed
            existing_lot.die_count = total_die
            existing_lot.pass_count = pass_count
            existing_lot.fail_count = fail_count
            existing_lot.yield_rate = yield_rate
            existing_lot.test_date = eff_finish
            existing_lot.beginning_time = eff_start
            existing_lot.ending_time = eff_finish
            if product_name:
                existing_lot.product_name = product_name
            if mp_tester:
                existing_lot.mp_tester = mp_tester
                existing_lot.test_machine = mp_tester
            if program:
                existing_lot.program = program
            if osat_name:
                existing_lot.osat_name = osat_name
            if remote_path:
                existing_lot.ftp_path = remote_path
            if user_id:
                existing_lot.user_id = user_id
                existing_lot.data_source = DataSource.manual
            db.commit()

            existing_bins = {
                b.bin_number: b
                for b in db.query(BinSummary).filter(BinSummary.lot_id == existing_lot.id).all()
            }
            for bin_no, (idx, bin_label) in sorted(bin_cols.items()):
                cnt = bin_counts.get(bin_no, 0)
                pct = (cnt / total_die * 100.0) if total_die > 0 else 0.0
                if bin_no in existing_bins:
                    bin_sum = existing_bins[bin_no]
                    bin_sum.count = cnt
                    bin_sum.percentage = pct
                    if bin_label:
                        bin_sum.bin_name = bin_label
                else:
                    db.add(BinSummary(
                        lot_id=existing_lot.id,
                        bin_number=bin_no,
                        bin_name=bin_label or f'Sbin{bin_no}',
                        site=0,
                        count=cnt,
                        percentage=pct,
                        data_range='final',
                    ))
            db.commit()
            created_lots.append(existing_lot)
        else:
            lot = Lot(
                filename=filename,
                storage_path=filepath,
                file_size=os.path.getsize(filepath),
                status=ProcessStatus.processed,
                data_source=DataSource.manual if user_id else DataSource.ftp,
                storage_type='local',
                upload_date=datetime.now(),
                user_id=user_id,
                product_name=product_name,
                lot_id=lot_id,
                wafer_id=wafer_id,
                data_type='CP_Yield',
                test_stage='CP_Yield',
                test_machine=mp_tester,
                mp_tester=mp_tester,
                program=program,
                die_count=total_die,
                pass_count=pass_count,
                fail_count=fail_count,
                yield_rate=yield_rate,
                osat_name=osat_name,
                ftp_path=remote_path,
                test_date=eff_finish,
                beginning_time=eff_start,
                ending_time=eff_finish,
            )
            db.add(lot)
            db.flush()

            for bin_no, (idx, bin_label) in sorted(bin_cols.items()):
                cnt = bin_counts.get(bin_no, 0)
                pct = (cnt / total_die * 100.0) if total_die > 0 else 0.0
                db.add(BinSummary(
                    lot_id=lot.id,
                    bin_number=bin_no,
                    bin_name=bin_label or f'Sbin{bin_no}',
                    site=0,
                    count=cnt,
                    percentage=pct,
                    data_range='final',
                ))
            db.commit()
            created_lots.append(lot)

    print(f"[okins_summary_parser] Successfully parsed and saved {len(created_lots)} wafer lots from {filename}")
    return created_lots
