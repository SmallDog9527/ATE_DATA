import os
import openpyxl
import pandas as pd
from sqlalchemy.orm import Session

def _canonical_osat_name(raw_name: str) -> str:
    """Normalize an OSAT name to its canonical display form."""
    if not raw_name:
        return "Chipmore"
    s = str(raw_name).strip()
    if "_" in s:
        s = s.split("_")[0].strip()
    mapping = {
        "chipmore": "Chipmore",
        "htks": "HTKS",
        "ksht": "HTKS",
        "htjs": "HTKS",
        "lbs": "LBS",
        "ucd": "UCD",
        "cmc": "CMC",
        "chipex": "Chipex",
        "fhec": "FHEC",
    }
    return mapping.get(s.lower(), s)


def parse_and_save_xls_summary(
    filepath: str,
    db: Session,
    user_id: int = None,
    osat_name: str = "Chipmore",
    from_ftp: bool = False,
) -> list:
    """
    Unified entry point for parsing XLS/XLSX summary reports.
    Dispatches parsing requests to the correct OSAT parser based on the factory name,
    with auto-detection support for KSHT, LBS, and UCD formats.
    """
    sheet_names = []
    is_xls = filepath.lower().endswith('.xls')
    
    # 1. Determine sheet names and fast-check Chipex header in read_only mode
    is_chipex = False
    try:
        if is_xls:
            import xlrd
            wb = xlrd.open_workbook(filepath, on_demand=True)
            sheet_names = wb.sheet_names()
        else:
            wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
            sheet_names = wb.sheetnames
            try:
                sh_chk = wb["Summary"] if "Summary" in sheet_names else (wb.worksheets[0] if wb.worksheets else None)
                if sh_chk is not None:
                    if hasattr(sh_chk, "reset_dimensions"):
                        sh_chk.reset_dimensions()
                    for row in sh_chk.iter_rows(max_row=10, values_only=True):
                        if not row:
                            continue
                        low_vals = [str(x).strip().lower() for x in row if x is not None]
                        if any("chipex" in v for v in low_vals) or ("wlcsplot" in low_vals and "waferid" in low_vals):
                            is_chipex = True
                            break
            finally:
                wb.close()
    except Exception as e:
        print(f"[xls_summary_parser] Error reading sheet names for auto-detection: {e}")

    if is_chipex:
        preserve_ftp_osat = bool(from_ftp or (user_id is None and osat_name and str(osat_name).strip().lower() != "chipmore"))
        target_osat = _canonical_osat_name(osat_name) if preserve_ftp_osat else "Chipex"
        print(f"[xls_summary_parser] Auto-detected Chipex Format, routing to Chipex summary parser with osat_name={target_osat!r}")
        from app.services.parsers.chipex_summary_parser import parse_and_save_chipex_summary
        return parse_and_save_chipex_summary(filepath, db, user_id, osat_name=target_osat)

    # 1.5 Auto-detection check for "VENDOR" -> "CHIPMORE" in the first sheet
    is_vendor_chipmore = False
    try:
        if is_xls:
            import xlrd
            wb = xlrd.open_workbook(filepath)
            sh = wb.sheet_by_index(0)
            for r in range(min(15, sh.nrows)):
                for c in range(sh.ncols):
                    val = str(sh.cell_value(r, c)).strip().upper()
                    if val == "VENDOR":
                        for offset in (1, 2):
                            if c + offset < sh.ncols:
                                next_val = str(sh.cell_value(r, c + offset)).strip().upper()
                                if next_val == "CHIPMORE":
                                    is_vendor_chipmore = True
                                    break
                if is_vendor_chipmore:
                    break
        else:
            wb = openpyxl.load_workbook(filepath, data_only=True)
            sh = wb.worksheets[0]
            max_r = min(15, sh.max_row or 15)
            max_c = min(30, sh.max_column or 30)
            for r in range(1, max_r + 1):
                for c in range(1, max_c + 1):
                    val = sh.cell(r, c).value
                    if val and str(val).strip().upper() == "VENDOR":
                        for offset in (1, 2):
                            if c + offset <= sh.max_column:
                                next_val = sh.cell(r, c + offset).value
                                if next_val and str(next_val).strip().upper() == "CHIPMORE":
                                    is_vendor_chipmore = True
                                    break
                if is_vendor_chipmore:
                    break
            wb.close()
    except Exception as e:
        print(f"[xls_summary_parser] Error checking VENDOR/CHIPMORE: {e}")

    # 1.6 Auto-detection check for UCD (first sheet, Row 3 Col 2 is Cust, Row 4 Col 2 is HMC)
    is_ucd = False
    try:
        if is_xls:
            import xlrd
            wb = xlrd.open_workbook(filepath)
            sh = wb.sheet_by_index(0)
            if sh.nrows >= 4 and sh.ncols >= 2:
                c2_header = str(sh.cell_value(2, 1)).strip().lower()
                c2_value = str(sh.cell_value(3, 1)).strip().upper()
                if c2_header == "cust" and c2_value == "HMC":
                    is_ucd = True
        else:
            wb = openpyxl.load_workbook(filepath, data_only=True)
            sh = wb.worksheets[0]
            if sh.max_row >= 4 and sh.max_column >= 2:
                c2_header = sh.cell(3, 2).value
                c2_value = sh.cell(4, 2).value
                if c2_header and str(c2_header).strip().lower() == "cust":
                    if c2_value and str(c2_value).strip().upper() == "HMC":
                        is_ucd = True
            wb.close()
    except Exception as e:
        print(f"[xls_summary_parser] Error checking UCD: {e}")

    # 1.7 Auto-detection check for FHEC (first sheet named 'INFO' with the FHEC header row)
    is_fhec = False
    try:
        from app.services.parsers.fhec_summary_parser import is_fhec_summary
        is_fhec = is_fhec_summary(filepath)
    except Exception as e:
        print(f"[xls_summary_parser] Error checking FHEC format: {e}")

    # 2. Determine parser name based on auto-detection or fallback to osat_name
    name = str(osat_name).strip().lower()
    if name == "htks":
        name = "ksht"
    
    
    if is_vendor_chipmore:
        print("[xls_summary_parser] Auto-detected Chipmore Format (has VENDOR: CHIPMORE)")
        name = "Chipmore"
    elif is_ucd:
        print("[xls_summary_parser] Auto-detected UCD Format (has Cust: HMC in first sheet)")
        name = "ucd"
    elif is_fhec:
        print("[xls_summary_parser] Auto-detected FHEC Format (has 'INFO' sheet with FHEC header row)")
        name = "fhec"
    elif "Bin_Summary" in sheet_names:
        # Resolve Chipmore vs LBS based on column headers inside Bin_Summary sheet
        is_lbs = True
        filename_lower = os.path.basename(filepath).lower()
        if "lbs" in filename_lower or (osat_name and "lbs" in str(osat_name).lower()):
            is_lbs = True
        else:
            try:
                with pd.ExcelFile(filepath) as xl:
                    df = xl.parse("Bin_Summary", nrows=15, header=None)
                for r in range(df.shape[0]):
                    val = df.iloc[r, 0]
                    if pd.notna(val) and str(val).strip().lower() == "lotid-waferid":
                        if df.shape[1] > 1:
                            col1_val = str(df.iloc[r, 1]).strip().lower()
                            if col1_val == "yield(%)":
                                is_lbs = False
                                break
                            elif col1_val in ("total test", "total tested"):
                                is_lbs = True
                                break
            except Exception as e:
                print(f"[xls_summary_parser] Error checking Bin_Summary columns: {e}")
            
        if is_lbs:
            print("[xls_summary_parser] Auto-detected LBS Format (has 'Bin_Summary' sheet with LBS columns)")
            name = "lbs"
        else:
            print("[xls_summary_parser] Auto-detected Chipmore Format (has 'Bin_Summary' sheet with Chipmore columns)")
            name = "Chipmore"
    elif "Lot" in sheet_names:
        print("[xls_summary_parser] Auto-detected KSHT Format 1 (has 'Lot' sheet)")
        name = "ksht"
    elif "Summary" in sheet_names:
        is_ksht_format2 = False
        try:
            if is_xls:
                import xlrd
                wb = xlrd.open_workbook(filepath)
                sh = wb.sheet_by_name("Summary")
                for r in range(min(10, sh.nrows)):
                    row_vals = [str(sh.cell_value(r, c)).strip().lower() for c in range(sh.ncols)]
                    if any("test start time" in val for val in row_vals):
                        is_ksht_format2 = True
                        break
            else:
                wb = openpyxl.load_workbook(filepath, read_only=True)
                sh = wb["Summary"]
                for row in sh.iter_rows(max_row=10, values_only=True):
                    if any(x is not None for x in row):
                        row_vals = [str(x).strip().lower() for x in row if x is not None]
                        if any("test start time" in val for val in row_vals):
                            is_ksht_format2 = True
                            break
                wb.close()
        except Exception as e:
            print(f"[xls_summary_parser] Error checking KSHT format 2 headers: {e}")
        
        if is_ksht_format2:
            print("[xls_summary_parser] Auto-detected KSHT Format 2 (has 'Test Start Time' header)")
            name = "ksht"

    # Fallback to filename-based detection if sheet detection didn't resolve it
    if name not in ("lbs", "ksht", "chipmore", "Chipmore", "ucd", "chipex", "fhec"):
        filename_lower = os.path.basename(filepath).lower()
        if "lbs" in filename_lower:
            print("[xls_summary_parser] Auto-detected LBS via filename")
            name = "lbs"
        elif "ksht" in filename_lower or "htks" in filename_lower:
            print("[xls_summary_parser] Auto-detected KSHT via filename")
            name = "ksht"
        elif "ucd" in filename_lower:
            print("[xls_summary_parser] Auto-detected UCD via filename")
            name = "ucd"
        elif "chipex" in filename_lower:
            print("[xls_summary_parser] Auto-detected Chipex via filename")
            name = "chipex"
        elif "fhec" in filename_lower:
            print("[xls_summary_parser] Auto-detected FHEC via filename")
            name = "fhec"

    preserve_ftp_osat = bool(from_ftp or (user_id is None and osat_name))
    ftp_osat_label = _canonical_osat_name(osat_name)
    print(
        f"[xls_summary_parser] Routing summary report parse with parser={name!r}, "
        f"caller_osat={osat_name!r}, preserve_ftp_osat={preserve_ftp_osat}"
    )

    # Try to detect FT reports first
    try:
        xl = pd.ExcelFile(filepath)
        if 'FT' in xl.sheet_names and 'Probe by wafer' in xl.sheet_names:
            target_osat = ftp_osat_label if preserve_ftp_osat else "UCD"
            print(f"[xls_summary_parser] Detected both 'Probe by wafer' and 'FT' sheets. Calling UCD CP/FT parsers with osat_name={target_osat!r}.")
            from app.services.parsers.ucd_summary_parser import parse_and_save_ucd_summary
            from app.services.parsers.ucd_ft_parser import parse_and_save_ucd_ft
            lots1 = parse_and_save_ucd_summary(filepath, db, user_id, osat_name=target_osat)
            lots2 = parse_and_save_ucd_ft(filepath, db, user_id, osat_name=target_osat)
            return lots1 + lots2
        elif 'FT' in xl.sheet_names:
            target_osat = ftp_osat_label if preserve_ftp_osat else "UCD"
            print(f"[xls_summary_parser] Detected 'FT' sheet, routing to UCD FT parser with osat_name={target_osat!r}")
            from app.services.parsers.ucd_ft_parser import parse_and_save_ucd_ft
            return parse_and_save_ucd_ft(filepath, db, user_id, osat_name=target_osat)

        df_head = pd.read_excel(filepath, nrows=10, header=None)
        has_cmc_ft = False
        for r in range(df_head.shape[0]):
            row_vals = [str(x).strip() for x in df_head.iloc[r].values if pd.notna(x)]
            if '温度' in row_vals and '流水号' in row_vals:
                has_cmc_ft = True
                break
        if has_cmc_ft:
            target_osat = ftp_osat_label if preserve_ftp_osat else "CMC"
            print(f"[xls_summary_parser] Detected CMC FT header columns, routing to CMC FT parser with osat_name={target_osat!r}")
            from app.services.parsers.cmc_ft_parser import parse_and_save_cmc_ft
            return parse_and_save_cmc_ft(filepath, db, user_id, osat_name=target_osat)
    except Exception as e:
        print(f"[xls_summary_parser] Error during FT detection: {e}")

    if name == "ksht":
        from app.services.parsers.ksht_summary_parser import parse_and_save_ksht_summary
        target_osat = ftp_osat_label if preserve_ftp_osat else "HTKS"
        return parse_and_save_ksht_summary(filepath, db, user_id, osat_name=target_osat)
    elif name == "fhec":
        from app.services.parsers.fhec_summary_parser import parse_and_save_fhec_summary
        target_osat = ftp_osat_label if preserve_ftp_osat else "FHEC"
        return parse_and_save_fhec_summary(filepath, db, user_id, osat_name=target_osat)
    elif name == "lbs":
        from app.services.parsers.lbs_summary_parser import parse_and_save_lbs_summary
        target_osat = ftp_osat_label if preserve_ftp_osat else "LBS"
        return parse_and_save_lbs_summary(filepath, db, user_id, osat_name=target_osat)
    elif name == "ucd":
        from app.services.parsers.ucd_summary_parser import parse_and_save_ucd_summary
        target_osat = ftp_osat_label if preserve_ftp_osat else "UCD"
        return parse_and_save_ucd_summary(filepath, db, user_id, osat_name=target_osat)
    elif name == "chipex":
        from app.services.parsers.chipex_summary_parser import parse_and_save_chipex_summary
        target_osat = ftp_osat_label if (preserve_ftp_osat and str(osat_name).strip().lower() != "chipmore") else "Chipex"
        return parse_and_save_chipex_summary(filepath, db, user_id, osat_name=target_osat)
    elif name in ("chipmore", "Chipmore") or not name:
        from app.services.parsers.chipmore_summary_parser import parse_and_save_chipmore_summary
        target_osat = ftp_osat_label if preserve_ftp_osat else "Chipmore"
        return parse_and_save_chipmore_summary(filepath, db, user_id, osat_name=target_osat)
    else:
        print(f"[xls_summary_parser] Warning: Unknown OSAT {osat_name!r}. Falling back to Chipmore parser.")
        from app.services.parsers.chipmore_summary_parser import parse_and_save_chipmore_summary
        target_osat = _canonical_osat_name(osat_name)
        return parse_and_save_chipmore_summary(filepath, db, user_id, osat_name=target_osat)
