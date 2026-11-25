import os
import shutil
import subprocess
import zipfile
import io
import tempfile
from fastapi import APIRouter, Depends, Query, UploadFile, File, Form, HTTPException, BackgroundTasks, Body, Request
from fastapi.responses import StreamingResponse, FileResponse
from sqlalchemy.orm import Session
from app.services.user_log_service import record_user_log
from sqlalchemy import desc, or_, func, and_
from typing import Optional, List
from datetime import datetime, timedelta
from pydantic import BaseModel
from app.core.database import get_db
from app.core.config import settings
from app.models.lot import Lot
from app.models.lot_share import LotShare
from app.models.user import User
from app.schemas.lot import LotResponse, LotListResponse
from datetime import datetime, timedelta, timezone
from app.services.parsers import parse_file
from app.models.bin_summary import BinSummary
from app.models.test_item import TestItem
from app.models.mp_yield_syl import MpYieldSylSession
from app.api.deps import get_current_user

router = APIRouter(prefix="/lots", tags=["lots"])

# STDF 文件扩展名（含 gzip 压缩格式）
STDF_EXTENSIONS = {'.stdf', '.std', '.stdf.gz', '.std.gz'}


def _is_stdf(filename: str) -> bool:
    """判断文件名是否为 STDF 格式"""
    name = filename.lower()
    for ext in STDF_EXTENSIONS:
        if name.endswith(ext):
            return True
    return False


def _stdf_base_name(filename: str) -> str:
    """获取 STDF 文件的基础名（去掉 .stdf/.std/.stdf.gz/.std.gz 后缀）"""
    name = filename
    for ext in ['.stdf.gz', '.std.gz', '.stdf', '.std']:
        if name.lower().endswith(ext):
            return name[:-len(ext)]
    return os.path.splitext(name)[0]


def _extract_rar_archive(archive_path: str, extract_dir: str) -> None:
    try:
        import rarfile

        with rarfile.RarFile(archive_path, "r") as rf:
            rf.extractall(extract_dir)
        return
    except Exception as rar_exc:
        result = subprocess.run(
            ["unar", "-quiet", "-force-overwrite", "-output-directory", extract_dir, archive_path],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            return

        msg = (result.stderr or result.stdout or str(rar_exc)).strip()
        raise HTTPException(
            status_code=400,
            detail=f"RAR 解压失败，请确认服务器可用 rarfile/unar: {msg or 'unknown error'}",
        )


def _extract_nested_archives(extract_dir: str, max_depth: int = 10) -> None:
    """Recursively extract nested ZIP/RAR archives inside extract_dir."""
    import uuid

    for _ in range(max_depth):
        archives = []
        for root, _, files in os.walk(extract_dir):
            for f in files:
                if f.lower().endswith(('.zip', '.rar')):
                    archives.append(os.path.join(root, f))
        if not archives:
            return

        for archive_path in archives:
            target_dir = os.path.join(
                os.path.dirname(archive_path),
                f"__extracted_{uuid.uuid4().hex}",
            )
            os.makedirs(target_dir, exist_ok=True)
            try:
                if archive_path.lower().endswith('.zip'):
                    with zipfile.ZipFile(archive_path, 'r') as z:
                        z.extractall(target_dir)
                else:
                    _extract_rar_archive(archive_path, target_dir)
                os.remove(archive_path)
            except Exception as e:
                print(f"[extract] Failed to extract nested archive {archive_path}: {e}")


def _collect_archive_data_files(extract_dir: str) -> list[str]:
    _extract_nested_archives(extract_dir)
    data_files = []
    for root, _, files in os.walk(extract_dir):
        for f in files:
            flower = f.lower()
            import re
            if flower.endswith('sum.csv') or flower.endswith('.mdb') or flower.endswith('.std') or flower.endswith('.txt'):
                continue
            if flower.endswith('.xls') and re.search(r't[123]_ft.*\.xls$', flower):
                continue
            if flower.endswith('.csv') or flower.endswith('.xls') or flower.endswith('.xlsx'):
                data_files.append(os.path.join(root, f))
            elif _is_stdf(f):
                from app.services.parsers.stdf_converter import convert_stdf_to_csv
                stdf_inner = os.path.join(root, f)
                csv_inner = os.path.join(root, _stdf_base_name(f) + '.csv')
                info = convert_stdf_to_csv(stdf_inner, csv_inner)
                if not info.get('error'):
                    data_files.append(csv_inner)
                    os.remove(stdf_inner)
            elif flower.endswith('.gz') and not _is_stdf(f):
                gz_inner = os.path.join(root, f)
                decompressed_inner_name = f[:-3]
                if not decompressed_inner_name.lower().endswith('.csv'):
                    decompressed_inner_name += '.csv'
                csv_inner = os.path.join(root, decompressed_inner_name)

                import gzip
                try:
                    with gzip.open(gz_inner, 'rb') as f_in:
                        with open(csv_inner, 'wb') as f_out:
                            shutil.copyfileobj(f_in, f_out)
                    data_files.append(csv_inner)
                    os.remove(gz_inner)
                except Exception as e:
                    print(f"[upload] Archive GZ extract failed {gz_inner}: {e}")
    return sorted(data_files, key=lambda p: (1 if p.lower().endswith(('.txt', '.xls', '.xlsx')) else 0, p))


def cleanup_temp_dir(path: str):
    try:
        import shutil
        abs_path = os.path.abspath(path)
        if "/tmp/upload_extract_" in abs_path:
            parts = abs_path.split(os.sep)
            extract_dir_idx = -1
            for idx, part in enumerate(parts):
                if part.startswith("upload_extract_"):
                    extract_dir_idx = idx
                    break
            if extract_dir_idx != -1:
                extract_dir = os.sep.join(parts[:extract_dir_idx + 1])
                if os.path.isdir(extract_dir):
                    has_files = False
                    for root, _, files in os.walk(extract_dir):
                        for f in files:
                            if f.lower().endswith(('.csv', '.txt', '.xls', '.xlsx', '.zip', '.rar', '.gz')):
                                has_files = True
                                break
                    if not has_files:
                        shutil.rmtree(extract_dir, ignore_errors=True)
                        print(f"[cleanup] Cleaned up temporary extract directory: {extract_dir}")
    except Exception as e:
        print(f"[cleanup] Error cleaning up temporary directory: {e}")


def _extract_data_archive(archive_path: str, filename: str) -> tuple[list[str], str]:
    ext = os.path.splitext(filename)[-1].lower()
    import uuid
    extract_dir = os.path.join("/tmp", f"upload_extract_{uuid.uuid4().hex}")
    os.makedirs(extract_dir, exist_ok=True)

    if ext == '.zip':
        with zipfile.ZipFile(archive_path, 'r') as z:
            z.extractall(extract_dir)
    elif ext == '.rar':
        _extract_rar_archive(archive_path, extract_dir)
    else:
        raise HTTPException(status_code=400, detail=f"不支持的压缩包格式: {ext}")

    data_files = _collect_archive_data_files(extract_dir)
    if not data_files:
        raise HTTPException(status_code=400, detail="压缩包中未找到 CSV、STDF、GZ 或 TXT 文件")
    return data_files, extract_dir

UPLOAD_DIR = os.path.expanduser(settings.UPLOAD_DIR)
DATA_DIR = os.path.join(UPLOAD_DIR, "Data")
SUMMARY_DIR = os.path.join(UPLOAD_DIR, "Summary")
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(SUMMARY_DIR, exist_ok=True)

def is_summary_file(fname: str) -> bool:
    name_lower = fname.lower()
    if name_lower.endswith(('.xls', '.xlsx')):
        return True
    if name_lower.endswith('.txt') and 'ets' in name_lower:
        return True
    return False



class CheckDuplicatesRequest(BaseModel):
    filenames: List[str]


@router.post("/check-duplicates")
def check_duplicate_lots(
    data: CheckDuplicatesRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Check if any filenames in the provided list already exist in active lot records.
    """
    duplicates = []
    for raw_name in data.filenames:
        name = os.path.basename(raw_name)
        base = os.path.splitext(name)[0]
        # Check active Lot records for exact name or standard converted names
        exists = db.query(Lot).filter(
            Lot.status != 'deleted',
            or_(
                Lot.filename == name,
                Lot.filename == f"{name}.zip",
                Lot.filename == f"{base}.csv",
                Lot.filename == f"{base}.csv.zip",
                Lot.filename == f"{base}.zip",
            )
        ).first()
        if exists:
            duplicates.append(raw_name)
    return {"duplicates": duplicates}


def _generate_unique_lot_name_and_path(base_filename: str, target_dir: str, db: Session) -> tuple:
    """
    Generate a unique non-conflicting lot filename and storage path by appending numeric suffix _1, _2, etc.
    """
    lower = base_filename.lower()
    if lower.endswith('.csv.zip'):
        root_name = base_filename[:-8]
        ext = '.csv.zip'
    elif lower.endswith('.stdf.gz') or lower.endswith('.std.gz') or lower.endswith('.csv.gz'):
        parts = base_filename.split('.')
        ext = '.' + '.'.join(parts[-2:])
        root_name = base_filename[:-len(ext)]
    else:
        root_name, ext = os.path.splitext(base_filename)

    candidate_name = base_filename
    candidate_path = os.path.join(target_dir, candidate_name)
    counter = 1

    while True:
        db_exists = db.query(Lot).filter(
            Lot.filename == candidate_name,
            Lot.status != 'deleted'
        ).first()
        disk_exists = os.path.exists(candidate_path)
        if not db_exists and not disk_exists:
            return candidate_name, candidate_path
        candidate_name = f"{root_name}_{counter}{ext}"
        candidate_path = os.path.join(target_dir, candidate_name)
        counter += 1

@router.post("/upload")
async def upload_files(
    background_tasks: BackgroundTasks,
    request: Request,
    files: List[UploadFile] = File(...),
    allow_duplicate: bool = Form(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    results = []
    for file in files:
        try:
            batch = await _process_upload(file, db, background_tasks, current_user.id, allow_duplicate=allow_duplicate)
            results.extend(batch)
            record_user_log(
                db=db,
                action="UPLOAD",
                target_type="LOT_DATA",
                target_name=file.filename,
                user=current_user,
                request=request,
                detail=f"Uploaded manual lot file {file.filename}",
            )
        except Exception as e:
            results.append({"filename": file.filename, "status": "failed", "error": str(e)})
            record_user_log(
                db=db,
                action="UPLOAD",
                target_type="LOT_DATA",
                target_name=file.filename,
                user=current_user,
                request=request,
                detail=f"Failed manual lot file upload ({file.filename}): {str(e)}",
            )
    return {"results": results}


async def _process_upload(file: UploadFile, db: Session, background_tasks: BackgroundTasks, user_id: int, allow_duplicate: bool = False):
    filename = file.filename
    ext = os.path.splitext(filename)[-1].lower()
    base_name = os.path.splitext(filename)[0]

    # Determine folder based on file type
    target_dir = SUMMARY_DIR if is_summary_file(filename) else DATA_DIR
    if allow_duplicate:
        filename, save_path = _generate_unique_lot_name_and_path(filename, target_dir, db)
    else:
        save_path = os.path.join(target_dir, filename)
        counter = 1
        while os.path.exists(save_path):
            new_filename = f"{base_name}_{counter}{ext}"
            save_path = os.path.join(target_dir, new_filename)
            counter += 1
        filename = os.path.basename(save_path)

    with open(save_path, "wb") as f:
        content = await file.read()
        f.write(content)

    # ── GZ 文件：先解压为 CSV ──────────────────────────────────────────
    is_gz = (ext == '.gz') and not _is_stdf(filename)
    if is_gz:
        decompressed_filename = filename[:-3]
        if not decompressed_filename.lower().endswith('.csv'):
            decompressed_filename += '.csv'
        
        decompressed_save_path = os.path.join(DATA_DIR, decompressed_filename)
        dec_base = os.path.splitext(decompressed_filename)[0]
        dec_ext = os.path.splitext(decompressed_filename)[1]
        dec_counter = 1
        while os.path.exists(decompressed_save_path):
            decompressed_save_path = os.path.join(DATA_DIR, f"{dec_base}_{dec_counter}{dec_ext}")
            dec_counter += 1
            
        import gzip
        try:
            with gzip.open(save_path, 'rb') as f_in:
                with open(decompressed_save_path, 'wb') as f_out:
                    shutil.copyfileobj(f_in, f_out)
        except Exception as e:
            if os.path.exists(save_path):
                os.remove(save_path)
            if os.path.exists(decompressed_save_path):
                os.remove(decompressed_save_path)
            raise HTTPException(status_code=400, detail=f"GZ 解压失败: {e}")
            
        if os.path.exists(save_path):
            os.remove(save_path)
            
        save_path = decompressed_save_path
        filename = os.path.basename(decompressed_save_path)
        ext = '.csv'

    # ── STDF 文件：先转换为 CSV ──────────────────────────────────────────
    if _is_stdf(filename):
        from app.services.parsers.stdf_converter import convert_stdf_to_csv
        csv_filename = _stdf_base_name(filename) + '.csv'
        # 避免 CSV 文件名冲突
        csv_save_path = os.path.join(DATA_DIR, csv_filename)
        csv_counter = 1
        while os.path.exists(csv_save_path):
            csv_base = _stdf_base_name(filename)
            csv_save_path = os.path.join(DATA_DIR, f"{csv_base}_{csv_counter}.csv")
            csv_counter += 1

        print(f"[upload] STDF 文件检测到，开始转换: {filename} → {os.path.basename(csv_save_path)}")
        stdf_info = convert_stdf_to_csv(save_path, csv_save_path)

        if stdf_info.get('error'):
            # 转换失败，删除已上传的 STDF 文件
            if os.path.exists(save_path):
                os.remove(save_path)
            raise HTTPException(status_code=400, detail=f"STDF 转换失败: {stdf_info['error']}")

        # 转换成功：删除原始 STDF 文件，只保留 CSV
        if os.path.exists(save_path):
            os.remove(save_path)

        # 将 CSV 路径纳入后续处理流程（无原始 ZIP，extract_dir=None）
        return await _process_csv_paths(
            [csv_save_path], os.path.basename(csv_save_path),
            None, None, db, background_tasks, user_id,
            allow_duplicate=allow_duplicate
        )

    # 如果是zip，解压找csv
    is_zip = ext == '.zip'
    csv_paths = [save_path]
    extract_dir = None
    if ext == '.rar':
        csv_paths, extract_dir = _extract_data_archive(save_path, filename)
        return await _process_csv_paths(
            csv_paths, filename, save_path,
            extract_dir, db, background_tasks, user_id,
            original_content=None,
            allow_duplicate=allow_duplicate
        )
    if is_zip:
        csv_paths, extract_dir = _extract_data_archive(save_path, filename)
        return await _process_csv_paths(
            csv_paths, filename, save_path,
            extract_dir, db, background_tasks, user_id,
            original_content=None,
            allow_duplicate=allow_duplicate
        )

    return await _process_csv_paths(
        csv_paths, filename, save_path if is_zip else None,
        extract_dir, db, background_tasks, user_id,
        original_content=content if not is_zip else None,
        allow_duplicate=allow_duplicate
    )


async def _process_csv_paths(
    csv_paths: list,
    original_filename: str,
    zip_save_path,          # Original ZIP file path (None if not zip)
    extract_dir,            # ZIP extraction directory (None if not zip)
    db: Session,
    background_tasks: BackgroundTasks,
    user_id: int,
    original_content: bytes = None,   # Raw bytes if not zip
    allow_duplicate: bool = False,
) -> list:
    """将 csv_paths 列表逐一创建 Lot 记录并触发后台解析任务"""
    is_zip = zip_save_path is not None
    results = []

    for csv_path in csv_paths:
        csv_name = os.path.basename(csv_path)

        # Check if file already exists in physical directory or Lot DB records (and not deleted)
        if is_zip:
            if not is_summary_file(csv_name):
                physical_zip_path = os.path.join(DATA_DIR, f"{csv_name}.zip")
                # 当前上传的原始 zip 刚被保存到 DATA_DIR，排除自身，避免误判"已存在"
                is_self = (zip_save_path is not None and os.path.abspath(physical_zip_path) == os.path.abspath(zip_save_path))
                if not is_self:
                    for p in (physical_zip_path, os.path.join(DATA_DIR, csv_name)):
                        if os.path.exists(p):
                            # 物理文件已存在：DB 有引用 → 真重复；无引用 → 上次失败的孤儿残留，清理后继续
                            ref = db.query(Lot).filter(
                                Lot.storage_path == p,
                                Lot.status != 'deleted'
                            ).first()
                            if ref:
                                raise HTTPException(status_code=400, detail=f"数据文件 '{csv_name}' 已存在，无需重复上传解析")
                            try:
                                os.remove(p)
                                print(f"[cleanup] Removed orphan upload artifact: {p}")
                            except Exception as e:
                                print(f"[cleanup] Failed to remove orphan artifact {p}: {e}")
            else:
                physical_sum_path = os.path.join(SUMMARY_DIR, csv_name)
                if os.path.exists(physical_sum_path):
                    raise HTTPException(status_code=400, detail=f"汇总文件 '{csv_name}' 已存在，无需重复上传解析")

        # Check if record already exists in database
        csv_base = os.path.splitext(csv_name)[0]
        existing_lot = db.query(Lot).filter(
            or_(
                Lot.filename == csv_name,
                Lot.filename == f"{csv_name}.zip",
                Lot.filename == f"{csv_base}.csv",
                Lot.filename == f"{csv_base}.csv.zip",
            ),
            Lot.status != 'deleted'
        ).first()
        if existing_lot:
            if not allow_duplicate:
                raise HTTPException(status_code=400, detail=f"Data record '{csv_name}' already exists in database")
            else:
                unique_csv_name, _ = _generate_unique_lot_name_and_path(csv_name, DATA_DIR, db)
                if unique_csv_name != csv_name:
                    new_csv_path = os.path.join(os.path.dirname(csv_path), unique_csv_name)
                    if os.path.exists(csv_path) and csv_path != new_csv_path:
                        try:
                            os.rename(csv_path, new_csv_path)
                            csv_path = new_csv_path
                        except Exception:
                            pass
                    csv_name = unique_csv_name

        if csv_name.lower().endswith(('.xls', '.xlsx')):
            try:
                from app.services.parsers.xls_summary_parser import parse_and_save_xls_summary
                created_lots = parse_and_save_xls_summary(csv_path, db, user_id, osat_name="chipmore")
                
                # XLS/XLSX Summary compression
                zip_path = csv_path + ".zip"
                with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
                    zf.write(csv_path, csv_name)
                
                if os.path.exists(zip_path) and os.path.getsize(zip_path) > 0:
                    if os.path.exists(csv_path):
                        os.remove(csv_path)
                    for lot in created_lots:
                        lot.storage_path = zip_path
                        db.add(lot)
                    db.commit()
                
                for lot in created_lots:
                    results.append({
                        "filename": csv_name,
                        "status": "processed",
                        "lot_id": lot.id
                    })
            except Exception as ex:
                import traceback
                traceback.print_exc()
                results.append({
                    "filename": csv_name,
                    "status": "failed",
                    "error": str(ex)
                })
            continue

        if csv_name.lower().endswith('.txt'):
            # Summary txt file
            lot_storage_path = csv_path
            lot_file_size = os.path.getsize(csv_path)
            lot_filename = csv_name

            # TXT Summary compression
            zip_path = csv_path + ".zip"
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
                zf.write(csv_path, csv_name)
            
            if os.path.exists(zip_path) and os.path.getsize(zip_path) > 0:
                if os.path.exists(csv_path):
                    os.remove(csv_path)
                lot_storage_path = zip_path
                lot_file_size = os.path.getsize(zip_path)

            lot = Lot(
                filename=lot_filename,
                storage_path=lot_storage_path,
                file_size=lot_file_size,
                status='processed',
                data_source='manual',
                storage_type='local',
                local_expires_at=datetime.now(timezone.utc) + timedelta(days=7),
                upload_date=datetime.now(timezone.utc),
                test_machine='ETS364',
                user_id=user_id,
                data_type='Summary',
            )

            from app.services.parsers.summary_parser import parse_summary_txt, apply_summary_to_csv, find_corresponding_csv_filename, save_program_bin_names_from_summary
            summary_data = parse_summary_txt(csv_path)
            if summary_data.get('beginning_time'):
                lot.beginning_time = summary_data['beginning_time']
                lot.test_date = summary_data['beginning_time']
            if summary_data.get('ending_time'):
                lot.ending_time = summary_data['ending_time']
            if summary_data.get('program'):
                lot.program = summary_data['program']
                prefix = summary_data['program'].split('_')[0]
                from app.models.product_mapping import ProductMapping
                mapping = db.query(ProductMapping).filter(
                    ProductMapping.program_prefix == prefix
                ).first()
                if mapping:
                    lot.product_name = mapping.product_name
                elif '_' in summary_data['program']:
                    lot.product_name = prefix.strip()

            db.add(lot)
            db.commit()
            db.refresh(lot)

            csv_mapped_name = find_corresponding_csv_filename(csv_name)
            csv_base = os.path.splitext(csv_mapped_name)[0]
            csv_lots = db.query(Lot).filter(
                Lot.filename.like(f"%{csv_base}%"),
                Lot.data_source == lot.data_source
            ).all()

            for csv_lot in csv_lots:
                apply_summary_to_csv(db, csv_lot.id, summary_data)

            # ── 将 Bin Name 信息保存到 ProgramBinName 缓存表 ──────────────────
            # 优先使用已匹配 CSV lot 的 program 名，其次使用 Summary 文件自身解析到的程序名
            program_for_bin = None
            for csv_lot in csv_lots:
                if csv_lot.program:
                    program_for_bin = csv_lot.program
                    break
            if not program_for_bin:
                program_for_bin = summary_data.get('program')
            if program_for_bin and summary_data.get('bins'):
                save_program_bin_names_from_summary(db, program_for_bin, summary_data['bins'])
                print(f"[upload] Summary bin names saved for program={program_for_bin!r}, "
                      f"bins={len(summary_data['bins'])}")


            results.append({
                "filename": lot_filename,
                "status": lot.status,
                "lot_id": lot.id
            })
            continue

        if is_zip:
            # Save the zipped file inside the persistent DATA_DIR instead of extract_dir
            if allow_duplicate:
                lot_filename, single_zip_path = _generate_unique_lot_name_and_path(f"{csv_name}.zip", DATA_DIR, db)
            else:
                single_zip_path = os.path.join(DATA_DIR, f"{csv_name}.zip")
                if os.path.exists(single_zip_path):
                    base_name = os.path.splitext(csv_name)[0]
                    counter = 1
                    while os.path.exists(single_zip_path):
                        single_zip_path = os.path.join(DATA_DIR, f"{base_name}_{counter}.csv.zip")
                        counter += 1
                lot_filename = os.path.basename(single_zip_path)
            with zipfile.ZipFile(single_zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
                zf.write(csv_path, csv_name)
            lot_storage_path = single_zip_path
            lot_file_size = os.path.getsize(single_zip_path)
        else:
            if allow_duplicate:
                lot_filename, lot_storage_path = _generate_unique_lot_name_and_path(csv_name, DATA_DIR, db)
                if csv_path != lot_storage_path and os.path.exists(csv_path):
                    try:
                        os.rename(csv_path, lot_storage_path)
                        csv_path = lot_storage_path
                    except Exception:
                        pass
            else:
                lot_storage_path = csv_path
                lot_filename = csv_name
            lot_file_size = os.path.getsize(lot_storage_path) if os.path.exists(lot_storage_path) else 0

        # 快速识别tester类型，提取基本元数据
        from app.services.parsers.detector import detect_tester
        tester = detect_tester(csv_path)
        # LBS 格式内部路由为 'LBS'，但在首页显示为 'STS8200'
        display_tester = 'STS8200' if tester == 'LBS' else tester

        # 创建LOT记录（先存pending状态）
        lot = Lot(
            filename=lot_filename,
            storage_path=lot_storage_path,
            file_size=lot_file_size,
            status='pending',
            data_source='manual',
            storage_type='local',
            local_expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            upload_date=datetime.now(timezone.utc),
            test_machine=display_tester,
            user_id=user_id,
        )

        # 快速解析表头获取基本信息
        meta = {}
        try:
            meta = _quick_parse_meta(csv_path, tester)
            lot.program = meta.get('program')
            lot.lot_id = meta.get('lot_id')
            lot.wafer_id = meta.get('wafer_id')
            lot.handler = meta.get('handler')
            lot.data_type = meta.get('test_stage')
            lot.total_testing_time = meta.get('total_testing_time')
            lot.idle_time = meta.get('idle_time')
            # test_date 已由 parser 统一处理为标准字符串（YYYY-MM-DD HH:MM:SS 或 YYYY-MM-DD）
            td_str = meta.get('test_date')
            if td_str:
                try:
                    if len(td_str) == 19:
                        lot.test_date = datetime.strptime(td_str, '%Y-%m-%d %H:%M:%S')
                    elif len(td_str) == 10:
                        lot.test_date = datetime.strptime(td_str, '%Y-%m-%d')
                except Exception:
                    pass

            # 提取并解析开始/结束时间
            for field in ['beginning_time', 'ending_time']:
                val = meta.get(field)
                if val:
                    from app.services.parsers.acco_parser import parse_datetime_str
                    std_val = parse_datetime_str(val)
                    if std_val:
                        try:
                            if len(std_val) == 19:
                                setattr(lot, field, datetime.strptime(std_val, '%Y-%m-%d %H:%M:%S'))
                            elif len(std_val) == 10:
                                setattr(lot, field, datetime.strptime(std_val, '%Y-%m-%d'))
                        except Exception:
                            pass
        except Exception:
            pass

        # Deduplicate raw test data when test_date, ending_time, data_type, and die_count all match an existing processed lot
        if not allow_duplicate:
            effective_dtype = lot.data_type
            if lot.program:
                prog_base = os.path.splitext(str(lot.program).upper())[0]
                if prog_base.endswith('_QA'):
                    effective_dtype = 'QA'
            parsed_die_count = meta.get('die_count')
            has_qa_tag = 'QA' in os.path.splitext(os.path.basename(lot_filename))[0].upper()
            if (
                lot.test_date is not None
                and lot.ending_time is not None
                and parsed_die_count is not None
                and effective_dtype
                and effective_dtype not in ('CP_Yield', 'FT_Yield', 'MP_Yield', 'Summary', 'CP_LOT')
            ):
                dup_query = db.query(Lot).filter(
                    Lot.status == 'processed',
                    Lot.test_date == lot.test_date,
                    Lot.ending_time == lot.ending_time,
                    Lot.data_type == effective_dtype,
                    Lot.die_count == parsed_die_count,
                )
                if has_qa_tag:
                    dup_query = dup_query.filter(Lot.filename.ilike('%qa%'))
                else:
                    dup_query = dup_query.filter(~Lot.filename.ilike('%qa%'))
                dup_lot = dup_query.order_by(Lot.id.asc()).first()
                if dup_lot:
                    if lot_storage_path and os.path.exists(lot_storage_path):
                        try:
                            os.remove(lot_storage_path)
                        except Exception:
                            pass
                    if is_zip and zip_save_path and os.path.exists(zip_save_path):
                        try:
                            os.remove(zip_save_path)
                        except Exception:
                            pass
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Duplicate data detected for '{csv_name}' "
                            f"(matches existing Lot #{dup_lot.id} with identical test_date, ending_time, data_type, and die_count)"
                        )
                    )

        db.add(lot)
        db.commit()
        db.refresh(lot)

        # 触发异步解析任务
        background_tasks.add_task(_parse_and_save_bg, lot.id, csv_path)

        results.append({
            "filename": lot_filename,
            "status": lot.status,
            "lot_id": lot.id
        })

    # 所有 CSV 处理完后删除原始 ZIP
    if is_zip and zip_save_path and os.path.exists(zip_save_path):
        os.remove(zip_save_path)

    return results


def _parse_and_save_bg(lot_id: int, csv_path: str):
    from app.core.database import SessionLocal
    db = SessionLocal()
    try:
        _parse_and_save(lot_id, csv_path, db)
    except Exception as e:
        print(f"[_parse_and_save_bg] error: {e}")
    finally:
        db.close()

def _quick_parse_meta(csv_path: str, tester: str) -> dict:
    """快速读取表头元数据，按 tester 类型路由到对应 parser"""
    from app.services.parsers import parse_file
    from app.services.stats import compute_final_die_count

    result = parse_file(csv_path)

    if result.error:
        return {}

    return {
        'program': result.program,
        'lot_id': result.lot_id,
        'wafer_id': result.wafer_id,
        'handler': result.handler,
        'test_stage': result.test_stage,
        'beginning_time': result.beginning_time,
        'ending_time': result.ending_time,
        'test_date': result.test_date,   # 已标准化的测试日期字符串
        'total_testing_time': result.total_testing_time,
        'idle_time': result.idle_time,
        'die_count': compute_final_die_count(result),
    }

def _parse_and_save(lot_id: int, csv_path: str, db: Session):
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot:
        return

    lot.status = 'processing'
    db.commit()

    try:
        result = parse_file(csv_path)
        print(f"[parse] 解析完成 error={result.error}")

        if result.error:
            raise Exception(result.error)

        # 更新开始/结束时间（以全量解析的结果为准）
        lot.program = result.program or lot.program
        lot.lot_id = result.lot_id
        lot.wafer_id = result.wafer_id
        lot.handler = result.handler or lot.handler
        lot.data_type = result.test_stage or lot.data_type
        lot.test_machine = result.tester or lot.test_machine
        if result.total_testing_time is not None:
            lot.total_testing_time = result.total_testing_time
        if result.idle_time is not None:
            lot.idle_time = result.idle_time

        import os, re
        
        # Determine Stage and QA by Program name
        if lot.program:
            prog_upper = lot.program.upper()
            if re.search(r'_V\d+', prog_upper):
                lot.stage = 'Room'
            elif re.search(r'_H\d+', prog_upper):
                lot.stage = 'Hot'
            elif re.search(r'_L\d+', prog_upper):
                lot.stage = 'Cold'
            
            import os
            prog_base = os.path.splitext(prog_upper)[0]
            if prog_base.endswith('_QA'):
                lot.data_type = 'QA'

        import os, re
        basename = os.path.basename(csv_path)

        # Feature sniffing regexes (for Lot ID and Wafer ID only now)
        cmc_match = re.match(r'^(T[123])_([^_]+)_([^_]+)_', basename, re.IGNORECASE)
        ucd_match = re.match(r'^([^_]+)_([Hh][Mm][Cc][^_]*)_', basename)

        if lot.osat_name == 'CMC' or (not lot.osat_name and cmc_match):
            # cmc_FT logic
            if cmc_match:
                lot.lot_id = cmc_match.group(2)
                lot.wafer_id = cmc_match.group(3)
                if not lot.osat_name and str(lot.data_type).upper() in ('FT', 'QA', 'FT_YIELD'):
                    lot.osat_name = 'CMC'
        elif lot.osat_name == 'UCD' or (not lot.osat_name and ucd_match):
            # UCD_FT logic
            if ucd_match:
                lot.wafer_id = ucd_match.group(1)
                lot.lot_id = ucd_match.group(2)
                if not lot.osat_name and str(lot.data_type).upper() in ('FT', 'QA', 'FT_YIELD'):
                    lot.osat_name = 'UCD'

        from app.services.parsers.acco_parser import parse_datetime_str
        for field in ['test_date', 'beginning_time', 'ending_time']:
            val = getattr(result, field, None)
            if val:
                std_val = parse_datetime_str(val)
                if std_val:
                    try:
                        if len(std_val) == 19:
                            setattr(lot, field, datetime.strptime(std_val, '%Y-%m-%d %H:%M:%S'))
                        elif len(std_val) == 10:
                            setattr(lot, field, datetime.strptime(std_val, '%Y-%m-%d'))
                    except Exception:
                        pass
        db.commit()

        # 保存Parquet
        parquet_dir = os.path.join(UPLOAD_DIR, 'parquet')
        os.makedirs(parquet_dir, exist_ok=True)
        parquet_path = os.path.join(parquet_dir, f"lot_{lot_id}.parquet")
        result.data.to_parquet(parquet_path, index=False)
        print(f"[parse] Parquet保存完成 {parquet_path}")

        lot.parquet_path = parquet_path

        # BIN 1/2 为 PASS，其他为 FAIL（业务规则，不依赖表头）
        PASS_BINS = [1, 2]

        lot.station_count = int(result.data['SITE_NUM'].nunique())

        if lot.program:
            from app.models.product_mapping import ProductMapping
            from app.api.routes.products import extract_program_prefix
            prefix = extract_program_prefix(lot.program)
            if prefix:
                mapping = db.query(ProductMapping).filter(
                    ProductMapping.program_prefix == prefix
                ).first()
                if mapping:
                    lot.product_name = mapping.product_name
                elif not lot.product_name and '_' in lot.program:
                    lot.product_name = lot.program.split('_')[0].strip()

        from app.services.stats import save_stats_to_db, run_lot_auto_check
        save_stats_to_db(lot, result, db, PASS_BINS)
        print(f"[parse] 统计计算完成")

        # 检查是否有已上传的 Summary txt 记录
        try:
            from app.services.parsers.summary_parser import get_summary_filename, parse_summary_txt, apply_summary_to_csv, save_program_bin_names_from_summary
            summary_filename = get_summary_filename(lot.filename)
            summary_base = os.path.splitext(summary_filename)[0]
            summary_lot = db.query(Lot).filter(
                Lot.data_type == 'Summary',
                Lot.filename.like(f"%{summary_base}%"),
                Lot.data_source == lot.data_source
            ).first()
            if summary_lot:
                print(f"[parse] Found existing Summary file: {summary_lot.filename}, applying to lot_id={lot.id}")
                summary_data = parse_summary_txt(summary_lot.storage_path)
                apply_summary_to_csv(db, lot.id, summary_data)
                # 同步 Bin Name 到 ProgramBinName 缓存（以 lot.program 为准）
                if lot.program and summary_data.get('bins'):
                    save_program_bin_names_from_summary(db, lot.program, summary_data['bins'])
        except Exception as e:
            print(f"[parse] Error applying existing Summary to Lot: {e}")


        # 默认执行自动 Check 功能，如果有配置指纹参数
        try:
            status = run_lot_auto_check(lot, db)
            if status:
                lot.check_status = status
                print(f"[parse] 自动 Check 计算完成: status={status}")
        except Exception as ex:
            print(f"[parse] 自动 Check 计算失败: {ex}")

        lot.status = 'processed'
        lot.finish_date = datetime.now(timezone.utc)

        # --- 自动数据压缩与临时文件清理 ---
        if lot.storage_path and os.path.exists(lot.storage_path):
            if lot.storage_path.lower().endswith('.csv'):
                zip_path = lot.storage_path + '.zip'
                try:
                    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
                        zf.write(lot.storage_path, os.path.basename(lot.storage_path))
                    if os.path.exists(zip_path) and os.path.getsize(zip_path) > 0:
                        os.remove(lot.storage_path)
                        lot.storage_path = zip_path
                        print(f"[cleanup] Compressed CSV to ZIP: {zip_path}")
                    else:
                        print(f"[cleanup] Warning: Zip creation failed or empty for {zip_path}")
                except Exception as e:
                    print(f"[cleanup] Failed to compress CSV to ZIP: {e}")

        # 如果是 ZIP 上传，解包出的临时 CSV 文件 csv_path 也应当被清理
        if csv_path and csv_path != lot.storage_path and os.path.exists(csv_path):
            if csv_path.lower().endswith('.csv'):
                try:
                    os.remove(csv_path)
                    print(f"[cleanup] Removed temporary CSV: {csv_path}")
                except Exception as e:
                    print(f"[cleanup] Failed to remove temporary CSV {csv_path}: {e}")
                
                # Clean up parent directory if empty
                cleanup_temp_dir(csv_path)

        db.commit()
        print(f"[parse] Parse completed successfully for lot_id={lot_id}")

    except Exception as e:
        import traceback
        print(f"[parse] Error: {e}")
        traceback.print_exc()
        try:
            db.rollback()
            lot = db.query(Lot).filter(Lot.id == lot_id).first()
            if lot:
                lot.status = 'failed'
                db.commit()
        except Exception:
            pass
        raise e



class ReparseRequest(BaseModel):
    ids: List[int]


def _prepare_reparse_csv(lot: Lot) -> tuple[str, Optional[str]]:
    resolved_path = lot.storage_path
    if not resolved_path or not os.path.exists(resolved_path):
        # Fallback to persistent storage locations if previous path was temporary or moved
        candidates = [
            f"/app/uploads/Summary/{lot.filename}.zip",
            f"/app/uploads/Summary/{lot.filename}",
            f"/app/uploads/Data/{lot.filename}.zip",
            f"/app/uploads/Data/{lot.filename}",
            f"/tmp/FTP/{lot.filename}",
        ]
        for cand in candidates:
            if os.path.exists(cand):
                resolved_path = cand
                lot.storage_path = cand
                break

    if not resolved_path or not os.path.exists(resolved_path):
        raise FileNotFoundError(f"Source file not found for LOT {lot.id}")

    lower_path = resolved_path.lower()
    if lower_path.endswith(('.csv', '.xls', '.xlsx', '.txt')):
        return resolved_path, None

    if lower_path.endswith('.zip'):
        tmp_dir = tempfile.mkdtemp(prefix=f"reparse_lot_{lot.id}_")
        with zipfile.ZipFile(resolved_path, 'r') as zf:
            members = [info for info in zf.infolist() if not info.is_dir()]
            valid_members = [
                info for info in members 
                if info.filename.lower().endswith(('.csv', '.xls', '.xlsx', '.txt'))
            ]
            if not valid_members:
                raise FileNotFoundError(f"ZIP source for LOT {lot.id} does not contain a valid test data/summary file")
            valid_members.sort(key=lambda info: len(info.filename.replace("\\", "/").split("/")))
            picked = valid_members[0]
            csv_path = os.path.join(tmp_dir, os.path.basename(picked.filename))
            with zf.open(picked) as src, open(csv_path, "wb") as dst:
                shutil.copyfileobj(src, dst)
        return csv_path, tmp_dir

    raise ValueError(f"Unsupported source file type for LOT {lot.id}: {resolved_path}")


def _reparse_lot_bg(lot_id: int):
    from app.core.database import SessionLocal
    from app.services.parsers.xls_summary_parser import parse_and_save_xls_summary

    db = SessionLocal()
    tmp_dir = None
    try:
        lot = db.query(Lot).filter(Lot.id == lot_id).first()
        if not lot:
            return
            
        csv_path, tmp_dir = _prepare_reparse_csv(lot)
        lower_csv_path = csv_path.lower()
        if lower_csv_path.endswith(('.xls', '.xlsx')):
            parse_and_save_xls_summary(csv_path, db, user_id=lot.user_id, osat_name=lot.osat_name)
        elif lower_csv_path.endswith('.txt') and 'ets' in lower_csv_path:
            # TXT Summary re-parse
            from app.services.parsers.summary_parser import parse_summary_txt, apply_summary_to_csv, find_corresponding_csv_filename
            summary_data = parse_summary_txt(csv_path)
            if summary_data.get('beginning_time'):
                lot.beginning_time = summary_data['beginning_time']
                lot.test_date = summary_data['beginning_time']
            if summary_data.get('ending_time'):
                lot.ending_time = summary_data['ending_time']
            if summary_data.get('tester'):
                lot.mp_tester = summary_data['tester']
            if summary_data.get('probecard'):
                lot.probecard = summary_data['probecard']
            if summary_data.get('program'):
                lot.program = summary_data['program']
            if summary_data.get('lot_id'):
                lot.lot_id = summary_data['lot_id']
            if summary_data.get('wafer_id'):
                lot.wafer_id = summary_data['wafer_id']
            if summary_data.get('handler'):
                lot.handler = summary_data['handler']
            db.commit()
            
            csv_mapped_name = find_corresponding_csv_filename(lot.filename)
            csv_base = os.path.splitext(csv_mapped_name)[0]
            csv_lots = db.query(Lot).filter(
                Lot.filename.like(f"%{csv_base}%"),
                Lot.data_source == lot.data_source
            ).all()
            for csv_lot in csv_lots:
                apply_summary_to_csv(db, csv_lot.id, summary_data)
        else:
            _parse_and_save(lot.id, csv_path, db)
    except Exception as e:
        print(f"[_reparse_lot_bg] error lot_id={lot_id}: {e}")
        lot = db.query(Lot).filter(Lot.id == lot_id).first()
        if lot:
            lot.status = 'failed'
            db.commit()
    finally:
        if tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        db.close()


@router.post("/reparse")
def reparse_lots(
    data: ReparseRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not data.ids:
        raise HTTPException(status_code=400, detail="No lot records selected")

    lots = db.query(Lot).filter(Lot.id.in_(data.ids)).all()
    if len(lots) != len(data.ids):
        raise HTTPException(status_code=404, detail="Some lot records do not exist")

    from app.models.lot import DataSource

    queued = []
    skipped = []
    for lot in lots:
        if lot.data_type == 'Summary':
            skipped.append({"id": lot.id, "reason": "summary"})
            continue
        if lot.data_source == DataSource.ftp:
            if current_user.role not in ['admin', 'eng']:
                skipped.append({"id": lot.id, "reason": "no permission"})
                continue
        elif current_user.role != 'admin' and lot.user_id != current_user.id:
            skipped.append({"id": lot.id, "reason": "no permission"})
            continue

        if not lot.storage_path or not os.path.exists(lot.storage_path):
            skipped.append({"id": lot.id, "reason": "source data file missing"})
            continue

        lower_path = lot.storage_path.lower()
        if not (lower_path.endswith('.csv') or lower_path.endswith('.zip') or lower_path.endswith('.xls') or lower_path.endswith('.xlsx')):
            skipped.append({"id": lot.id, "reason": "unsupported source file type"})
            continue

        if not lower_path.endswith('.xls') and not lower_path.endswith('.xlsx'):
            lot.status = 'pending'
        queued.append(lot.id)
        background_tasks.add_task(_reparse_lot_bg, lot.id)

    if not queued:
        return {
            "message": "No lot records can be reparsed",
            "ids": [],
            "skipped": skipped,
        }

    db.commit()
    return {
        "message": f"Submitted {len(queued)} lot record(s) for reparsing",
        "ids": queued,
        "skipped": skipped,
    }


@router.get("/mp-yield/overview")
def get_mp_yield_overview(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    range_type: str = Query("month"),
    range_value: Optional[int] = Query(3),
    months: Optional[int] = Query(None),
    product_name: Optional[str] = None,
    bypass_cache: bool = False,
):
    """
    Get per-product overview statistics for the MP Yield overview tab.
    Only counts FTP-sourced data. Returns:
    - Per-product: wafer count, bin1_k (PASS/1000 integer), avg yield,
                   avg_wafer_time_h, top5 fail bins (pct = bin_cnt/total_die)
    - Weekly trend: output (wafers/week) and avg yield per week
    """
    try:
        from app.models.lot import DataSource
        from collections import defaultdict

        # Sanitize parameters if called directly in python outside FastAPI request context
        if type(months).__name__ == 'Query':
            months = None
        if type(range_value).__name__ == 'Query':
            range_value = None
        if type(range_type).__name__ == 'Query':
            range_type = "month"
        if type(product_name).__name__ == 'Query':
            product_name = None

        if range_type == "all":
            range_value = None

        redis_key = f"mp_yield_overview:{range_type}:{range_value}:{months}:{product_name or ''}"
        from app.core.redis_client import get_redis
        import json
        
        r_client = None
        try:
            r_client = get_redis()
        except Exception as re:
            print(f"[redis] Failed to get redis client: {re}")
            
        if r_client and not bypass_cache:
            try:
                cached_val = r_client.get(redis_key)
                if cached_val:
                    print(f"[redis] Cache hit for key: {redis_key}")
                    return json.loads(cached_val)
            except Exception as re:
                print(f"[redis] Cache read failed for key {redis_key}: {re}")

        if months is not None:
            range_type = "month"
            range_value = months

        # All users have read access to CP_Yield summary metrics
        filters = [
            Lot.data_type == "CP_Yield",
            Lot.status != "deleted",
        ]

        if range_type == "month":
            val = range_value if range_value is not None else 3
            cutoff = datetime.now(timezone.utc) - timedelta(days=val * 30)
            filters.append(Lot.test_date >= cutoff)
        elif range_type == "year":
            val = range_value if range_value is not None else 1
            cutoff = datetime.now(timezone.utc) - timedelta(days=val * 365)
            filters.append(Lot.test_date >= cutoff)
        elif range_type == "lot":
            val = range_value if range_value is not None else 20
            # Get recent N distinct lot IDs for CP_Yield
            recent_lots_q = (
                db.query(Lot.lot_id)
                .filter(
                    Lot.data_type == "CP_Yield",
                    Lot.status != "deleted",
                )
            )
            # All users can query recent lot list
            if product_name:
                recent_lots_q = recent_lots_q.filter(Lot.product_name.ilike(f"%{product_name}%"))
            recent_lots_results = (
                recent_lots_q.group_by(Lot.lot_id)
                .order_by(func.max(Lot.test_date).desc())
                .limit(val)
                .all()
            )
            recent_lot_ids = [r[0] for r in recent_lots_results] if recent_lots_results else []
            if not recent_lot_ids:
                return {"products": [], "weekly_output": [], "weekly_yield": []}
            filters.append(Lot.lot_id.in_(recent_lot_ids))
        elif range_type == "all":
            # No date/lot filter
            pass

        # ── Build dedup filter subquery ──────────────────────────────────────
        def _latest_ids_filter(extra_filter=None):
            q = db.query(func.max(Lot.id)).filter(*filters)
            if extra_filter is not None:
                q = q.filter(extra_filter)
            return q.group_by(Lot.lot_id, Lot.wafer_id).subquery()

        pname_filter = Lot.product_name.ilike(f"%{product_name}%") if product_name else None

        base_q = db.query(Lot).filter(*filters)
        if pname_filter is not None:
            base_q = base_q.filter(pname_filter)

        latest_ids_sq = _latest_ids_filter(pname_filter)
        lots = base_q.filter(Lot.id.in_(latest_ids_sq)).all()

        if not lots:
            return {"products": [], "weekly_output": [], "weekly_yield": [], "osats": []}

        lot_ids = [lot.id for lot in lots]

        # Fetch non-zero fail bin summaries (site=0 = all-site, excluding bin 1 PASS)
        bin_map: dict = {}
        for idx_start in range(0, len(lot_ids), 10000):
            chunk_lids = lot_ids[idx_start:idx_start + 10000]
            bin_rows = (
                db.query(BinSummary.lot_id, BinSummary.bin_number, BinSummary.count)
                .filter(
                    BinSummary.lot_id.in_(chunk_lids),
                    BinSummary.site == 0,
                    BinSummary.bin_number != 1,
                    BinSummary.count > 0,
                )
                .all()
            )
            for b_lot_id, b_num, b_cnt in bin_rows:
                bin_map.setdefault(b_lot_id, {})[b_num] = b_cnt

        # ── Grouping by (product_name, osat_name) ─────────────────────────────
        group_lots: dict = defaultdict(list)
        for lot in lots:
            pname = lot.product_name or "(unknown)"
            osat = ("Chipmore" if not lot.osat_name or lot.osat_name.lower() == "chipmore" else ("HTKS" if lot.osat_name.lower() in ("ksht", "htks", "htjs") else ("LBS" if lot.osat_name.lower() == "lbs" else lot.osat_name)))
            group_lots[(pname, osat)].append(lot)

        products = []
        for (pname, osat), plots in group_lots.items():
            wafer_count = len(plots)
            total_pass = sum((lot.pass_count or 0) for lot in plots)
            total_die  = sum((lot.die_count  or 0) for lot in plots)
            avg_yield  = (total_pass / total_die * 100.0) if total_die > 0 else 0.0

            # Fail bin aggregation
            fail_bin_totals: dict = defaultdict(int)
            for lot in plots:
                for bin_num, cnt in bin_map.get(lot.id, {}).items():
                    if bin_num != 1:   # bin1 = PASS
                        fail_bin_totals[bin_num] += cnt

            top5_bins = sorted(fail_bin_totals.items(), key=lambda x: -x[1])[:5]
            # pct = bin_count / total_die
            top5 = [
                {
                    "bin": f"Sbin{b}",
                    "count": cnt,
                    "pct": round(cnt / total_die * 100, 2) if total_die > 0 else 0.0,
                }
                for b, cnt in top5_bins
            ]

            durations_h = []
            for lot in plots:
                if lot.beginning_time and lot.ending_time:
                    diff_s = (lot.ending_time - lot.beginning_time).total_seconds()
                    if diff_s > 0:
                        durations_h.append(diff_s / 3600.0)
            
            avg_wafer_time_h = None
            if durations_h:
                durations_h.sort(reverse=True)
                n = len(durations_h)
                drop_count = int(n * 0.3)
                if drop_count > 0 and n - 2 * drop_count > 0:
                    middle = durations_h[drop_count : n - drop_count]
                else:
                    middle = durations_h
                if middle:
                    avg_wafer_time_h = round(sum(middle) / len(middle), 2)

            products.append({
                "product_name": pname,
                "osat": osat.upper() if osat.lower() in ("ksht", "htks") else osat,
                "wafers": wafer_count,
                "bin1_k": int(total_pass // 1000),       # integer K
                "avg_yield": round(avg_yield, 2),
                "avg_wafer_time_h": avg_wafer_time_h,
                "top5_fail_bins": top5,
            })

        # Sort by wafer count descending
        products.sort(key=lambda x: -x["wafers"])

        # ── Weekly trend ─────────────────────────────────────────────────────
        week_data: dict = defaultdict(lambda: {"pass": 0, "die": 0, "wafers": 0})
        for lot in lots:
            if lot.test_date:
                td = lot.test_date
                if td.tzinfo is None:
                    td = td.replace(tzinfo=timezone.utc)
                year, week, _ = td.isocalendar()
                wkey = f"{year}-W{week:02d}"
                week_data[wkey]["pass"]   += lot.pass_count or 0
                week_data[wkey]["die"]    += lot.die_count  or 0
                week_data[wkey]["wafers"] += 1

        sorted_weeks = sorted(week_data.keys())

        weekly_output = [{"week": w, "wafers": week_data[w]["wafers"]} for w in sorted_weeks]
        weekly_yield  = [
            {
                "week": w,
                "yield": round(week_data[w]["pass"] / week_data[w]["die"] * 100.0, 2)
                if week_data[w]["die"] > 0 else 0.0,
            }
            for w in sorted_weeks
        ]

        # ── OSAT aggregation ─────────────────────────────────────────────────
        osat_bin1_totals = defaultdict(int)
        for lot in lots:
            osat = ("Chipmore" if not lot.osat_name or lot.osat_name.lower() == "chipmore" else ("HTKS" if lot.osat_name.lower() in ("ksht", "htks", "htjs") else ("LBS" if lot.osat_name.lower() == "lbs" else lot.osat_name)))
            osat_bin1_totals[osat] += lot.pass_count or 0

        osats = [
            {
                "osat_name": name,
                "bin1_k": int(total_pass // 1000)
            }
            for name, total_pass in osat_bin1_totals.items()
        ]


        # --- Add has_syl flag ---
        from app.models.mp_yield_syl import MpYieldSylSession
        syl_product_names = [p['product_name'] for p in products if p['product_name']]
        syl_set = set()
        if syl_product_names:
            syl_rows = db.query(func.lower(MpYieldSylSession.product_name)).filter(
                func.lower(MpYieldSylSession.product_name).in_([name.lower() for name in syl_product_names])
            ).all()
            syl_set = {row[0] for row in syl_rows}
        
        for p in products:
            p['has_syl'] = (p['product_name'] or '').lower() in syl_set
        # ------------------------

        result_data = {
            "products": products,
            "weekly_output": weekly_output,
            "weekly_yield": weekly_yield,
            "osats": osats,
        }

        if r_client:
            try:
                r_client.setex(redis_key, 691200, json.dumps(result_data))
                print(f"[redis] Cache set for key: {redis_key}")
            except Exception as re:
                print(f"[redis] Cache write failed for key {redis_key}: {re}")

        return result_data

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))



@router.get("/mp-yield/list")
def get_mp_yield_list(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    lot_id: Optional[str] = None,
    wafer_id: Optional[str] = None,
    product_name: Optional[str] = None,
    mp_tester: Optional[str] = None,
    osat_name: Optional[str] = None,
    program: Optional[str] = None,
    test_date_from: Optional[str] = None,
    test_date_to: Optional[str] = None,
    range_type: Optional[str] = None,
    range_value: Optional[int] = None,
    include_syl: bool = Query(False),
    syl_over_total: bool = Query(False),
    syl_session_id: Optional[int] = None,
    grid_filters: Optional[str] = None,
):
    """
    Get a list of MP Yield records with horizontally pivoted sbin1-sbin130 values.
    """
    try:
        query = _mp_yield_scope_query(
            db,
            lot_id=lot_id, wafer_id=wafer_id, product_name=product_name,
            mp_tester=mp_tester, osat_name=osat_name, program=program,
            test_date_from=test_date_from, test_date_to=test_date_to,
            range_type=range_type, range_value=range_value,
        )
        if grid_filters:
            import json
            try:
                gf = json.loads(grid_filters)
                for col_key, filter_info in gf.items():
                    if col_key == "total":
                        col_key = "die_count"
                    elif col_key == "pass":
                        col_key = "pass_count"
                        
                    filter_type = filter_info.get("filterType")
                    filter_val = filter_info.get("filter")
                    filter_type_cond = filter_info.get("type")
                    
                    if col_key == "yield_rate" and filter_val is not None:
                        try: filter_val = float(filter_val) / 100.0
                        except: pass
                        if filter_info.get("filterTo") is not None:
                            try: filter_info["filterTo"] = float(filter_info["filterTo"]) / 100.0
                            except: pass
                            
                    if hasattr(Lot, col_key):
                        col_attr = getattr(Lot, col_key)
                        if filter_type == "number":
                            if filter_type_cond == "equals":
                                query = query.filter(col_attr == filter_val)
                            elif filter_type_cond == "notEqual":
                                query = query.filter(col_attr != filter_val)
                            elif filter_type_cond == "lessThan":
                                query = query.filter(col_attr < filter_val)
                            elif filter_type_cond == "lessThanOrEqual":
                                query = query.filter(col_attr <= filter_val)
                            elif filter_type_cond == "greaterThan":
                                query = query.filter(col_attr > filter_val)
                            elif filter_type_cond == "greaterThanOrEqual":
                                query = query.filter(col_attr >= filter_val)
                            elif filter_type_cond == "inRange":
                                filter_to = filter_info.get("filterTo")
                                query = query.filter(col_attr >= filter_val, col_attr <= filter_to)
                        elif filter_type == "text":
                            if filter_type_cond == "contains":
                                query = query.filter(col_attr.ilike(f"%{filter_val}%"))
                            elif filter_type_cond == "equals":
                                query = query.filter(col_attr == filter_val)
                            elif filter_type_cond == "startsWith":
                                query = query.filter(col_attr.ilike(f"{filter_val}%"))
                            elif filter_type_cond == "endsWith":
                                query = query.filter(col_attr.ilike(f"%{filter_val}"))
            except Exception as e:
                pass

        if grid_filters:
            import json
            try:
                gf = json.loads(grid_filters)
                for col_key, filter_info in gf.items():
                    if col_key == "total":
                        col_key = "die_count"
                    elif col_key == "pass":
                        col_key = "pass_count"
                        
                    filter_type = filter_info.get("filterType")
                    filter_val = filter_info.get("filter")
                    filter_type_cond = filter_info.get("type")
                    
                    if col_key == "yield_rate" and filter_val is not None:
                        try: filter_val = float(filter_val) / 100.0
                        except: pass
                        if filter_info.get("filterTo") is not None:
                            try: filter_info["filterTo"] = float(filter_info["filterTo"]) / 100.0
                            except: pass
                            
                    if hasattr(Lot, col_key):
                        col_attr = getattr(Lot, col_key)
                        if filter_type == "number":
                            if filter_type_cond == "equals":
                                query = query.filter(col_attr == filter_val)
                            elif filter_type_cond == "notEqual":
                                query = query.filter(col_attr != filter_val)
                            elif filter_type_cond == "lessThan":
                                query = query.filter(col_attr < filter_val)
                            elif filter_type_cond == "lessThanOrEqual":
                                query = query.filter(col_attr <= filter_val)
                            elif filter_type_cond == "greaterThan":
                                query = query.filter(col_attr > filter_val)
                            elif filter_type_cond == "greaterThanOrEqual":
                                query = query.filter(col_attr >= filter_val)
                            elif filter_type_cond == "inRange":
                                filter_to = filter_info.get("filterTo")
                                query = query.filter(col_attr >= filter_val, col_attr <= filter_to)
                        elif filter_type == "text":
                            if filter_type_cond == "contains":
                                query = query.filter(col_attr.ilike(f"%{filter_val}%"))
                            elif filter_type_cond == "equals":
                                query = query.filter(col_attr == filter_val)
                            elif filter_type_cond == "startsWith":
                                query = query.filter(col_attr.ilike(f"{filter_val}%"))
                            elif filter_type_cond == "endsWith":
                                query = query.filter(col_attr.ilike(f"%{filter_val}"))
            except Exception as e:
                pass

        total = query.count()
        lots = query.order_by(desc(Lot.test_date), desc(Lot.id)).offset(
            (page - 1) * page_size
        ).limit(page_size).all()
        
        lot_ids = [lot.id for lot in lots]
        bin_summaries_map = {}
        if lot_ids:
            bins = db.query(BinSummary).filter(BinSummary.lot_id.in_(lot_ids)).all()
            for b in bins:
                if b.lot_id not in bin_summaries_map:
                    bin_summaries_map[b.lot_id] = {}
                bin_summaries_map[b.lot_id][b.bin_number] = b.count
                
        # Load SYL sessions for page products (used only when include_syl=1)
        syl_sessions_map = {}
        if include_syl:
            page_products = {(lot.product_name or "").strip().lower() for lot in lots if lot.product_name}
            syl_sessions_map = _load_sessions_by_products(db, page_products)

        # 计算当前页各 Lot 在 OSAT_CP 中的已上传去重 wafer 数量
        cp_counts_map = {}
        lot_keys = list(set((lot.product_name, lot.lot_id) for lot in lots if lot.product_name and lot.lot_id))
        if lot_keys:
            lot_ids_in_page = [k[1] for k in lot_keys]
            product_names_in_page = [k[0] for k in lot_keys]
            
            from sqlalchemy import not_
            counts_q = (
                db.query(
                    Lot.product_name,
                    Lot.lot_id,
                    func.count(func.distinct(Lot.wafer_id))
                )
                .filter(
                    Lot.data_type == 'CP',
                    Lot.status != 'deleted',
                    Lot.lot_id.in_(lot_ids_in_page),
                    Lot.product_name.in_(product_names_in_page),
                    not_(Lot.filename.ilike("%qa%")),
                    not_(Lot.filename.ilike("%cp_lot%")),
                    not_(Lot.filename.ilike("%merged%")),
                    not_(Lot.filename.ilike("%合并%"))
                )
                .group_by(Lot.product_name, Lot.lot_id)
                .all()
            )
            for prod, lid, cnt in counts_q:
                if prod and lid:
                    cp_counts_map[(prod.strip().lower(), lid.strip().lower())] = cnt

        items = []
        for lot in lots:
            lot_bins = bin_summaries_map.get(lot.id, {})
            test_date_str = ""
            if lot.test_date:
                test_date_str = lot.test_date.strftime("%Y-%m-%d %H:%M:%S")
                
            test_start_str = ""
            if lot.beginning_time:
                test_start_str = lot.beginning_time.strftime("%Y-%m-%d %H:%M:%S")
                
            duration_h = None
            if lot.beginning_time and lot.ending_time:
                diff_s = (lot.ending_time - lot.beginning_time).total_seconds()
                if diff_s > 0:
                    duration_h = round(diff_s / 3600.0, 2)
                    
            prod_key = (lot.product_name.strip().lower() if lot.product_name else "",
                        lot.lot_id.strip().lower() if lot.lot_id else "")
            cp_wafer_count = cp_counts_map.get(prod_key, 0)

            total_die = lot.die_count or 0
            yield_pct = round((lot.yield_rate or 0.0) * 100.0, 2)
            sbin66_cnt = lot_bins.get(66, 0)
            ink_loss = round((sbin66_cnt / total_die) * 100.0, 2) if total_die > 0 and sbin66_cnt else 0.0
            test_yield = round(yield_pct + ink_loss, 2)

            item = {
                "id": lot.id,
                "osat_name": ("Chipmore" if not lot.osat_name or lot.osat_name.lower() == "chipmore" else ("HTKS" if lot.osat_name.lower() in ("ksht", "htks", "htjs") else ("LBS" if lot.osat_name.lower() == "lbs" else lot.osat_name))),
                "test_start": test_start_str,
                "test_date": test_date_str,
                "duration_h": duration_h,
                "product_name": lot.product_name or "",
                "lot_id": lot.lot_id or "",
                "wafer_id": lot.wafer_id or "",
                "total": total_die,
                "pass": lot.pass_count or 0,
                "yield_rate": yield_pct,
                "ink_loss": ink_loss,
                "test_yield": test_yield,
                "program": lot.program or "",
                "mp_tester": lot.mp_tester or "",
                "probecard": lot.probecard or "",
                "cp_wafer_count": cp_wafer_count,
            }
            
            for sbin_idx in range(1, 131):
                item[f"sbin{sbin_idx}"] = lot_bins.get(sbin_idx, 0)
            if include_syl:
                sess_list = syl_sessions_map.get((lot.product_name or "").strip().lower())
                syl_res = _judge_lot_syl(lot, lot_bins, sess_list, fixed_session_id=syl_session_id) if sess_list else None
                item["syl"] = syl_res
                item["syl_over"] = bool(syl_res and syl_res.get("over"))
                
            items.append(item)
            
        payload = {
            "total": total,
            "items": items,
            "page": page,
            "page_size": page_size
        }
        if include_syl and syl_over_total:
            scope_q = _mp_yield_scope_query(
                db,
                lot_id=lot_id, wafer_id=wafer_id, product_name=product_name,
                mp_tester=mp_tester, osat_name=osat_name, program=program,
                test_date_from=test_date_from, test_date_to=test_date_to,
                range_type=range_type, range_value=range_value,
            )
            scope_q = scope_q.order_by(desc(Lot.test_date), desc(Lot.id))
            payload["syl_over_total"] = len(_collect_syl_over_ids(db, scope_q, fixed_session_id=syl_session_id, has_date_filter=bool(test_date_from or test_date_to or range_type)))
        return payload
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


# ── MP-Yield SYL/SBL setup sessions ─────────────────────────────────────────


class SylRuleItem(BaseModel):
    """One parsed SYL/SBL rule belonging to a session."""
    label: str = ""
    bins: List[int] = []
    param: str = ""
    pct: float = 0.0
    direction: str = "lte"  # "gte": yield lower bound (e.g. Bin1), "lte": fail-bin upper bound


class SylSessionCreate(BaseModel):
    product_name: str
    raw_text: str = ""
    rules: List[SylRuleItem] = []


def _syl_session_to_dict(s: MpYieldSylSession) -> dict:
    return {
        "id": s.id,
        "product_name": s.product_name,
        "setup_time": s.setup_time.isoformat() if s.setup_time else None,
        "raw_text": s.raw_text or "",
        "rules": s.rules or [],
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


@router.get("/mp-yield/syl")
def get_mp_yield_syl_sessions(
    product_name: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all SYL/SBL setup sessions of one product (Device), oldest first."""
    name = (product_name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="product_name is required")
    sessions = (
        db.query(MpYieldSylSession)
        .filter(func.lower(MpYieldSylSession.product_name) == name.lower())
        .order_by(MpYieldSylSession.setup_time.asc(), MpYieldSylSession.id.asc())
        .all()
    )
    return {"sessions": [_syl_session_to_dict(s) for s in sessions]}


@router.post("/mp-yield/syl")
def create_mp_yield_syl_session(
    payload: SylSessionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a new SYL/SBL setup session for a product (admin/engineer only)."""
    if current_user.role not in ("admin", "eng"):
        raise HTTPException(status_code=403, detail="No permission to create SYL settings")
    name = (payload.product_name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="product_name is required")
    rules = []
    for r in payload.rules or []:
        if not r.bins or r.pct < 0:
            continue
        rules.append({
            "label": r.label or "",
            "bins": list(dict.fromkeys(int(b) for b in r.bins if b >= 1)),
            "param": r.param or "",
            "pct": float(r.pct),
            "direction": r.direction if r.direction in ("gte", "lte") else "lte",
        })
    if not rules:
        raise HTTPException(status_code=400, detail="No valid SYL rules in payload")
    sess = MpYieldSylSession(
        product_name=name,
        setup_time=datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None),
        raw_text=payload.raw_text or "",
        rules=rules,
        created_by=current_user.id,
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return _syl_session_to_dict(sess)


@router.delete("/mp-yield/syl/{session_id}")
def delete_mp_yield_syl_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a SYL/SBL setup session (admin/engineer or its creator only)."""
    sess = db.query(MpYieldSylSession).filter(MpYieldSylSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="SYL session not found")
    if current_user.role not in ("admin", "eng") and sess.created_by != current_user.id:
        raise HTTPException(status_code=403, detail="No permission to delete this SYL session")

    db.delete(sess)
    db.commit()
    return {"status": "success", "id": session_id}


@router.get("/mp-yield/syl-over")
def get_mp_yield_syl_over(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    lot_id: Optional[str] = None,
    wafer_id: Optional[str] = None,
    product_name: Optional[str] = None,
    mp_tester: Optional[str] = None,
    osat_name: Optional[str] = None,
    program: Optional[str] = None,
    test_date_from: Optional[str] = None,
    test_date_to: Optional[str] = None,
    range_type: Optional[str] = None,
    range_value: Optional[int] = None,
    syl_session_id: Optional[int] = None,
    grid_filters: Optional[str] = None,
):
    """
    Paginated MP-Yield wafer list filtered server-side to rows that exceed an
    applicable SYL session.
    """
    try:
        query = _mp_yield_scope_query(
            db,
            lot_id=lot_id, wafer_id=wafer_id, product_name=product_name,
            mp_tester=mp_tester, osat_name=osat_name, program=program,
            test_date_from=test_date_from, test_date_to=test_date_to,
            range_type=range_type, range_value=range_value,
        )
        if grid_filters:
            import json
            try:
                gf = json.loads(grid_filters)
                for col_key, filter_info in gf.items():
                    if col_key == "total":
                        col_key = "die_count"
                    elif col_key == "pass":
                        col_key = "pass_count"
                        
                    filter_type = filter_info.get("filterType")
                    filter_val = filter_info.get("filter")
                    filter_type_cond = filter_info.get("type")
                    
                    if col_key == "yield_rate" and filter_val is not None:
                        try: filter_val = float(filter_val) / 100.0
                        except: pass
                        if filter_info.get("filterTo") is not None:
                            try: filter_info["filterTo"] = float(filter_info["filterTo"]) / 100.0
                            except: pass
                            
                    if hasattr(Lot, col_key):
                        col_attr = getattr(Lot, col_key)
                        if filter_type == "number":
                            if filter_type_cond == "equals":
                                query = query.filter(col_attr == filter_val)
                            elif filter_type_cond == "notEqual":
                                query = query.filter(col_attr != filter_val)
                            elif filter_type_cond == "lessThan":
                                query = query.filter(col_attr < filter_val)
                            elif filter_type_cond == "lessThanOrEqual":
                                query = query.filter(col_attr <= filter_val)
                            elif filter_type_cond == "greaterThan":
                                query = query.filter(col_attr > filter_val)
                            elif filter_type_cond == "greaterThanOrEqual":
                                query = query.filter(col_attr >= filter_val)
                            elif filter_type_cond == "inRange":
                                filter_to = filter_info.get("filterTo")
                                query = query.filter(col_attr >= filter_val, col_attr <= filter_to)
                        elif filter_type == "text":
                            if filter_type_cond == "contains":
                                query = query.filter(col_attr.ilike(f"%{filter_val}%"))
                            elif filter_type_cond == "equals":
                                query = query.filter(col_attr == filter_val)
                            elif filter_type_cond == "startsWith":
                                query = query.filter(col_attr.ilike(f"{filter_val}%"))
                            elif filter_type_cond == "endsWith":
                                query = query.filter(col_attr.ilike(f"%{filter_val}"))
            except Exception as e:
                pass
        base_q = query.order_by(desc(Lot.test_date), desc(Lot.id))

        has_date_filter = bool(test_date_from or test_date_to or range_type)
        hit_ids = _collect_syl_over_ids(
            db, base_q, fixed_session_id=syl_session_id, has_date_filter=has_date_filter
        )
        total = len(hit_ids)
        page_ids = hit_ids[(page - 1) * page_size: (page - 1) * page_size + page_size]

        lots = []
        if page_ids:
            lot_map = {l.id: l for l in db.query(Lot).filter(Lot.id.in_(page_ids)).all()}
            lots = [lot_map[i] for i in page_ids if i in lot_map]

        page_products = {(lot.product_name or "").strip().lower() for lot in lots if lot.product_name}
        session_map = _load_sessions_by_products(db, page_products)

        lot_ids = [lot.id for lot in lots]
        bin_summaries_map = {}
        if lot_ids:
            bins = db.query(BinSummary).filter(BinSummary.lot_id.in_(lot_ids)).all()
            for b in bins:
                bin_summaries_map.setdefault(b.lot_id, {})[b.bin_number] = b.count

        cp_counts_map = {}
        lot_keys = list(set((lot.product_name, lot.lot_id) for lot in lots if lot.product_name and lot.lot_id))
        if lot_keys:
            lot_ids_in_page = [k[1] for k in lot_keys]
            product_names_in_page = [k[0] for k in lot_keys]

            from sqlalchemy import not_
            counts_q = (
                db.query(
                    Lot.product_name,
                    Lot.lot_id,
                    func.count(func.distinct(Lot.wafer_id))
                )
                .filter(
                    Lot.data_type == 'CP',
                    Lot.status != 'deleted',
                    Lot.lot_id.in_(lot_ids_in_page),
                    Lot.product_name.in_(product_names_in_page),
                    not_(Lot.filename.ilike("%qa%")),
                    not_(Lot.filename.ilike("%cp_lot%")),
                    not_(Lot.filename.ilike("%merged%")),
                    not_(Lot.filename.ilike("%合并%"))
                )
                .group_by(Lot.product_name, Lot.lot_id)
                .all()
            )
            for prod, lid, cnt in counts_q:
                if prod and lid:
                    cp_counts_map[(prod.strip().lower(), lid.strip().lower())] = cnt

        items = []
        for lot in lots:
            lot_bins = bin_summaries_map.get(lot.id, {})
            test_date_str = ""
            if lot.test_date:
                test_date_str = lot.test_date.strftime("%Y-%m-%d %H:%M:%S")

            test_start_str = ""
            if lot.beginning_time:
                test_start_str = lot.beginning_time.strftime("%Y-%m-%d %H:%M:%S")

            duration_h = None
            if lot.beginning_time and lot.ending_time:
                diff_s = (lot.ending_time - lot.beginning_time).total_seconds()
                if diff_s > 0:
                    duration_h = round(diff_s / 3600.0, 2)

            prod_key = (lot.product_name.strip().lower() if lot.product_name else "",
                        lot.lot_id.strip().lower() if lot.lot_id else "")
            cp_wafer_count = cp_counts_map.get(prod_key, 0)

            total_die = lot.die_count or 0
            yield_pct = round((lot.yield_rate or 0.0) * 100.0, 2)
            sbin66_cnt = lot_bins.get(66, 0)
            ink_loss = round((sbin66_cnt / total_die) * 100.0, 2) if total_die > 0 and sbin66_cnt else 0.0
            test_yield = round(yield_pct + ink_loss, 2)

            item = {
                "id": lot.id,
                "osat_name": ("Chipmore" if not lot.osat_name or lot.osat_name.lower() == "chipmore" else ("HTKS" if lot.osat_name.lower() in ("ksht", "htks", "htjs") else ("LBS" if lot.osat_name.lower() == "lbs" else lot.osat_name))),
                "test_start": test_start_str,
                "test_date": test_date_str,
                "duration_h": duration_h,
                "product_name": lot.product_name or "",
                "lot_id": lot.lot_id or "",
                "wafer_id": lot.wafer_id or "",
                "total": total_die,
                "pass": lot.pass_count or 0,
                "yield_rate": yield_pct,
                "ink_loss": ink_loss,
                "test_yield": test_yield,
                "program": lot.program or "",
                "mp_tester": lot.mp_tester or "",
                "probecard": lot.probecard or "",
                "cp_wafer_count": cp_wafer_count,
            }

            for sbin_idx in range(1, 131):
                item[f"sbin{sbin_idx}"] = lot_bins.get(sbin_idx, 0)

            sess = session_map.get((lot.product_name or "").strip().lower())
            syl_res = _judge_lot_syl(lot, lot_bins, sess, fixed_session_id=syl_session_id) if sess else None
            item["syl"] = syl_res
            item["syl_over"] = bool(syl_res and syl_res.get("over"))

            items.append(item)

        return {
            "total": total,
            "items": items,
            "page": page,
            "page_size": page_size
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/mp-yield/export")
def export_mp_yield_excel(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    lot_id: Optional[str] = None,
    wafer_id: Optional[str] = None,
    product_name: Optional[str] = None,
    mp_tester: Optional[str] = None,
    osat_name: Optional[str] = None,
    program: Optional[str] = None,
    test_date_from: Optional[str] = None,
    test_date_to: Optional[str] = None,
    range_type: Optional[str] = None,
    range_value: Optional[int] = None,
    syl_over_only: bool = Query(False),
    syl_session_id: Optional[int] = None,
    grid_filters: Optional[str] = None,
    sort_col: Optional[str] = None,
    sort_dir: Optional[str] = None,
    req_id: Optional[str] = Query(None, alias="t"),
):
    """Export the filtered MP-Yield rows (same filters as the detail list) to
    an Excel workbook with two sheets: raw bin counts and bin percentages.
    When sort_col/sort_dir are given the rows follow that order (matching the
    grid sort) instead of the default test-date order."""
    try:
        from functools import cmp_to_key
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment

        query = _mp_yield_scope_query(
            db,
            lot_id=lot_id, wafer_id=wafer_id, product_name=product_name,
            mp_tester=mp_tester, osat_name=osat_name, program=program,
            test_date_from=test_date_from, test_date_to=test_date_to,
            range_type=range_type, range_value=range_value,
        )
        if grid_filters:
            import json
            try:
                gf = json.loads(grid_filters)
                for col_key, filter_info in gf.items():
                    if col_key == "total":
                        col_key = "die_count"
                    elif col_key == "pass":
                        col_key = "pass_count"
                        
                    filter_type = filter_info.get("filterType")
                    filter_val = filter_info.get("filter")
                    filter_type_cond = filter_info.get("type")
                    
                    if col_key == "yield_rate" and filter_val is not None:
                        try: filter_val = float(filter_val) / 100.0
                        except: pass
                        if filter_info.get("filterTo") is not None:
                            try: filter_info["filterTo"] = float(filter_info["filterTo"]) / 100.0
                            except: pass
                            
                    if hasattr(Lot, col_key):
                        col_attr = getattr(Lot, col_key)
                        if filter_type == "number":
                            if filter_type_cond == "equals":
                                query = query.filter(col_attr == filter_val)
                            elif filter_type_cond == "notEqual":
                                query = query.filter(col_attr != filter_val)
                            elif filter_type_cond == "lessThan":
                                query = query.filter(col_attr < filter_val)
                            elif filter_type_cond == "lessThanOrEqual":
                                query = query.filter(col_attr <= filter_val)
                            elif filter_type_cond == "greaterThan":
                                query = query.filter(col_attr > filter_val)
                            elif filter_type_cond == "greaterThanOrEqual":
                                query = query.filter(col_attr >= filter_val)
                            elif filter_type_cond == "inRange":
                                filter_to = filter_info.get("filterTo")
                                query = query.filter(col_attr >= filter_val, col_attr <= filter_to)
                        elif filter_type == "text":
                            if filter_type_cond == "contains":
                                query = query.filter(col_attr.ilike(f"%{filter_val}%"))
                            elif filter_type_cond == "equals":
                                query = query.filter(col_attr == filter_val)
                            elif filter_type_cond == "startsWith":
                                query = query.filter(col_attr.ilike(f"{filter_val}%"))
                            elif filter_type_cond == "endsWith":
                                query = query.filter(col_attr.ilike(f"%{filter_val}"))
            except Exception as e:
                pass
        base_q = query.order_by(desc(Lot.test_date), desc(Lot.id))

        hit_ids = None
        if syl_over_only:
            has_date_filter = bool(test_date_from or test_date_to or range_type)
            hit_ids = _collect_syl_over_ids(
                db, base_q, fixed_session_id=syl_session_id, has_date_filter=has_date_filter
            )

        item_keys = ["osat_name", "product_name", "lot_id", "wafer_id", "total", "pass",
                     "yield_rate", "ink_loss", "test_yield", "program", "mp_tester", "probecard",
                     "test_start", "test_date", "duration_h"]
        numeric_keys = {"total", "pass", "yield_rate", "ink_loss", "test_yield", "duration_h"}

        rows: list = []

        step = 1500
        offset = 0
        while True:
            if hit_ids is not None:
                chunk_ids = hit_ids[offset: offset + step]
                if not chunk_ids:
                    break
                lot_map = {l.id: l for l in db.query(Lot).filter(Lot.id.in_(chunk_ids)).all()}
                chunk_lots = [lot_map[i] for i in chunk_ids if i in lot_map]
                offset += step
            else:
                chunk_lots = base_q.offset(offset).limit(step).all()
                if not chunk_lots:
                    break
                offset += step
            if not chunk_lots:
                continue
            cids = [l.id for l in chunk_lots]
            bin_rows = db.query(BinSummary).filter(BinSummary.lot_id.in_(cids)).all()
            bins_map: dict = {}
            for b in bin_rows:
                bins_map.setdefault(b.lot_id, {})[b.bin_number] = b.count
            chunk_products = {(l.product_name or "").strip().lower() for l in chunk_lots if l.product_name}
            session_map = _load_sessions_by_products(db, chunk_products)
            for lot in chunk_lots:
                test_start = lot.beginning_time.strftime("%Y-%m-%d %H:%M:%S") if lot.beginning_time else ""
                test_date = lot.test_date.strftime("%Y-%m-%d %H:%M:%S") if lot.test_date else ""
                duration_h = ""
                if lot.beginning_time and lot.ending_time:
                    diff_s = (lot.ending_time - lot.beginning_time).total_seconds()
                    if diff_s > 0:
                        duration_h = round(diff_s / 3600.0, 2)
                bins = bins_map.get(lot.id, {})
                prod_key = (lot.product_name or "").strip().lower()
                sess = session_map.get(prod_key)
                syl_res = _judge_lot_syl(lot, bins, sess, fixed_session_id=syl_session_id) if sess else None
                syl_details = (syl_res.get("details") or []) if (syl_res and syl_res.get("over")) else []
                total_die = lot.die_count or 0
                yield_pct = round((lot.yield_rate or 0.0) * 100.0, 2)
                sbin66_cnt = bins.get(66, 0)
                ink_loss = round((sbin66_cnt / total_die) * 100.0, 2) if total_die > 0 and sbin66_cnt else 0.0
                test_yield = round(yield_pct + ink_loss, 2)
                row = {
                    "osat_name": ("Chipmore" if not lot.osat_name or lot.osat_name.lower() == "chipmore" else ("HTKS" if lot.osat_name.lower() in ("ksht", "htks", "htjs") else ("LBS" if lot.osat_name.lower() == "lbs" else lot.osat_name))),
                    "product_name": lot.product_name or "",
                    "lot_id": lot.lot_id or "",
                    "wafer_id": lot.wafer_id or "",
                    "total": total_die,
                    "pass": lot.pass_count or 0,
                    "yield_rate": yield_pct,
                    "ink_loss": ink_loss,
                    "test_yield": test_yield,
                    "program": lot.program or "",
                    "mp_tester": lot.mp_tester or "",
                    "probecard": lot.probecard or "",
                    "test_start": test_start,
                    "test_date": test_date,
                    "duration_h": duration_h,
                    "syl_details": syl_details,
                }
                for bi in range(1, 131):
                    row[f"sbin{bi}"] = bins.get(bi, 0)
                rows.append(row)

        sort_field = (sort_col or "").strip()
        sort_direction = (sort_dir or "").strip().lower()
        print("mp_yield_export req", req_id, "sort_col=", sort_col, "sort_dir=", sort_dir)
        if sort_field and sort_direction in ("asc", "desc"):
            allowed = set(item_keys) | {f"sbin{i}" for i in range(1, 131)}
            if sort_field in allowed:
                desc_order = sort_direction == "desc"

                def _num_val(v):
                    try:
                        return float(v)
                    except (TypeError, ValueError):
                        return None

                def _row_key(row):

                    raw = row.get(sort_field)
                    if raw is None or raw == "":
                        return (1, None)
                    if sort_field in numeric_keys or sort_field.startswith("sbin"):
                        return (0, _num_val(raw))
                    return (0, str(raw))

                _row_vals = [_row_key(r) for r in rows]

                def _cmp_values(ka, kb, desc):
                    if ka[0] != kb[0]:
                        return -1 if ka[0] < kb[0] else 1
                    if ka[1] is None and kb[1] is None:
                        return 0
                    if ka[1] is None:
                        return 1
                    if kb[1] is None:
                        return -1
                    if desc:
                        return -1 if ka[1] > kb[1] else (1 if ka[1] < kb[1] else 0)
                    return -1 if ka[1] < kb[1] else (1 if ka[1] > kb[1] else 0)

                def _cmp(a, b):
                    return _cmp_values(_row_vals[a], _row_vals[b], desc_order)

                order = sorted(range(len(rows)), key=cmp_to_key(_cmp))
                rows = [rows[i] for i in order]

        wb = Workbook()
        ws_pct = wb.active
        ws_pct.title = "百分比"
        ws_count = wb.create_sheet("数量")
        headers = ["OSAT", "Device", "LOT ID", "WAFER ID", "TOTAL", "PASS", "YIELD",
                   "ink_loss", "TestYield", "Test Program", "MP Tester", "Probe Card",
                   "Test Start", "Test End", "Time(h)"]
        active_bins = []
        for i in range(1, 131):
            if any(r.get(f"sbin{i}", 0) > 0 for r in rows):
                active_bins.append(i)
        bin_headers = [f"Sbin{i}" for i in active_bins]
        full_headers = headers + bin_headers

        head_font = Font(bold=True, color="FFFFFF")
        head_fill = PatternFill("solid", fgColor="2563EB")
        for ws in (ws_count, ws_pct):
            ws.append(full_headers)
            for c_idx in range(1, len(full_headers) + 1):
                cell = ws.cell(row=1, column=c_idx)
                cell.font = head_font
                cell.fill = head_fill
                cell.alignment = Alignment(horizontal="center")
            ws.freeze_panes = "A2"

        red_fill = PatternFill("solid", fgColor="FEE2E2")
        red_font = Font(color="B91C1C", bold=True)

        for row in rows:
            head = [row[k] for k in item_keys]
            bin_vals = [row[f"sbin{i}"] for i in active_bins]
            ws_count.append(head + bin_vals)
            die = row["total"] or 0
            pct_vals = [round((v / die * 100.0), 2) if die > 0 and v else 0 for v in bin_vals]
            ws_pct.append(head + pct_vals)

            details = row.get("syl_details") or []
            if details:
                is_yield_over = any(
                    d.get("direction") == "gte" or (d.get("bins") and (1 in d["bins"] or 2 in d["bins"]))
                    for d in details
                )
                if is_yield_over:
                    for ws in (ws_count, ws_pct):
                        cell = ws.cell(row=ws.max_row, column=7)
                        cell.fill = red_fill
                        cell.font = red_font

                for d in details:
                    if d.get("direction") == "lte" and d.get("bins"):
                        for b in d["bins"]:
                            if b in active_bins:
                                col_idx = len(headers) + active_bins.index(b) + 1
                                for ws in (ws_count, ws_pct):
                                    cell = ws.cell(row=ws.max_row, column=col_idx)
                                    cell.fill = red_fill
                                    cell.font = red_font

        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        fname = "CP_Yield_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".xlsx"
        record_user_log(
            db=db,
            action="DOWNLOAD",
            target_type="REPORT",
            target_name=fname,
            user=current_user,
            request=request,
            detail="Exported MP yield Excel report",
        )
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

# ── MP-Yield SYL judgement helpers ───────────────────────────────────────────


def _load_sessions_by_products(db: Session, product_names) -> dict:
    """Load SYL sessions for products (case-insensitive) -> {lower_product: [asc sessions]}."""
    out: dict = {}
    names = {(p or "").strip().lower() for p in product_names if p and (p or "").strip()}
    if not names:
        return out
    rows = (
        db.query(MpYieldSylSession)
        .filter(func.lower(MpYieldSylSession.product_name).in_(list(names)))
        .order_by(MpYieldSylSession.setup_time.asc(), MpYieldSylSession.id.asc())
        .all()
    )
    for row in rows:
        out.setdefault((row.product_name or "").strip().lower(), []).append(row)
    return out


def _judge_lot_syl(lot: Lot, lot_bins: dict, sessions_asc, fixed_session_id: Optional[int] = None) -> Optional[dict]:
    """
    Judge one wafer row against an applicable SYL session.
    If fixed_session_id is provided, evaluate against that specific session.
    Otherwise evaluate based on the wafer test start time (beginning_time or test_date):
      - If t >= S_last.setup_time: use S_last
      - If S_k.setup_time <= t < S_{k+1}.setup_time: use S_k
      - If t < S_0.setup_time:
          use S_0 if t >= S_0.setup_time - timedelta(days=183) (6 months prior)
          otherwise None
    Rule direction:
      'gte' (Bin1 / yield rules): over spec when actual < pct
      'lte' (fail-bin rules):     over spec when actual > pct
    """
    if not sessions_asc:
        return None

    chosen = None
    if fixed_session_id is not None:
        for s in sessions_asc:
            if s.id == fixed_session_id:
                chosen = s
                break
    else:
        ref_time = lot.beginning_time or lot.test_date
        if ref_time is None:
            return None
        if getattr(ref_time, "tzinfo", None) is not None:
            ref_time = ref_time.replace(tzinfo=None)

        first_st = sessions_asc[0].setup_time
        if first_st and getattr(first_st, "tzinfo", None) is not None:
            first_st = first_st.replace(tzinfo=None)

        if first_st and ref_time < first_st:
            if ref_time >= first_st - timedelta(days=183):
                chosen = sessions_asc[0]
        else:
            for s in reversed(sessions_asc):
                st = s.setup_time
                if st and getattr(st, "tzinfo", None) is not None:
                    st = st.replace(tzinfo=None)
                if st and ref_time >= st:
                    chosen = s
                    break

    if chosen is None:
        return None

    die = lot.die_count or 0
    details = []
    for r in chosen.rules or []:
        bins = r.get("bins") or []
        if not bins:
            continue
        cnt = 0
        for b in bins:
            try:
                cnt += int(lot_bins.get(int(b), 0) or 0)
            except (TypeError, ValueError):
                pass
        ratio = (cnt / die * 100.0) if die > 0 else 0.0
        pct = float(r.get("pct") or 0.0)
        direction = r.get("direction") or ("gte" if 1 in bins else "lte")
        if direction == "gte":
            over = ratio < pct
        else:
            over = ratio > pct
        if over:
            details.append({
                "label": r.get("label") or ("Bin" + "+".join(str(b) for b in bins)),
                "bins": [int(b) for b in bins],
                "param": r.get("param") or "",
                "pct": round(pct, 4),
                "actual": round(ratio, 4),
                "direction": direction,
            })
    return {
        "session_id": chosen.id,
        "setup_time": chosen.setup_time.isoformat() if chosen.setup_time else None,
        "over": len(details) > 0,
        "details": details,
    }


def _mp_yield_scope_query(
    db: Session,
    *,
    lot_id=None, wafer_id=None, product_name=None, mp_tester=None,
    osat_name=None, program=None, test_date_from=None, test_date_to=None,
    range_type=None, range_value=None,
):
    """Build the filtered, de-duplicated MP-Yield scope query (no ordering)."""
    from app.models.lot import DataSource
    query = db.query(Lot).filter(Lot.data_type == 'CP_Yield', Lot.status != 'deleted')

    from sqlalchemy import select
    latest_wafer_run_ids = (
        db.query(func.max(Lot.id))
        .filter(Lot.data_type == 'CP_Yield', Lot.status != 'deleted')
        .group_by(Lot.lot_id, Lot.wafer_id)
        .subquery()
    )
    query = query.filter(Lot.id.in_(select(latest_wafer_run_ids.c[0])))

    if lot_id:
        query = query.filter(Lot.lot_id.ilike(f"%{lot_id}%"))
    if wafer_id:
        query = query.filter(Lot.wafer_id.ilike(f"%{wafer_id}%"))
    if product_name:
        query = query.filter(Lot.product_name.ilike(f"%{product_name}%"))
    if osat_name:
        if osat_name.upper() in ("HTKS", "HTJS", "KSHT"):
            query = query.filter(or_(
                Lot.osat_name.ilike("%HTKS%"),
                Lot.osat_name.ilike("%HTJS%"),
                Lot.osat_name.ilike("%KSHT%")
            ))
        elif osat_name.lower() == "chipmore":
            query = query.filter(or_(Lot.osat_name.ilike(f"%{osat_name}%"), Lot.osat_name.is_(None)))
        else:
            query = query.filter(Lot.osat_name.ilike(f"%{osat_name}%"))
    if program:
        query = query.filter(Lot.program.ilike(f"%{program}%"))
    if mp_tester:
        if mp_tester == "(unknown)":
            query = query.filter(or_(Lot.mp_tester == "(unknown)", Lot.mp_tester.is_(None)))
        else:
            query = query.filter(Lot.mp_tester.ilike(f"%{mp_tester}%"))

    if range_type:
        if range_type == "month":
            val = range_value if range_value is not None else 3
            cutoff = datetime.now(timezone.utc) - timedelta(days=val * 30)
            query = query.filter(Lot.test_date >= cutoff)
        elif range_type == "year":
            val = range_value if range_value is not None else 1
            cutoff = datetime.now(timezone.utc) - timedelta(days=val * 365)
            query = query.filter(Lot.test_date >= cutoff)
        elif range_type == "lot":
            val = range_value if range_value is not None else 20
            recent_lots_q = (
                db.query(Lot.lot_id)
                .filter(
                    Lot.data_source == DataSource.ftp,
                    Lot.data_type == "CP_Yield",
                    Lot.status != "deleted",
                )
            )
            if product_name:
                recent_lots_q = recent_lots_q.filter(Lot.product_name.ilike(f"%{product_name}%"))
            recent_lots_results = (
                recent_lots_q.group_by(Lot.lot_id)
                .order_by(func.max(Lot.test_date).desc())
                .limit(val)
                .all()
            )
            recent_lot_ids = [r[0] for r in recent_lots_results] if recent_lots_results else []
            query = query.filter(Lot.lot_id.in_(recent_lot_ids))
        elif range_type == "all":
            pass
    else:
        def _parse_filter_date(val):
            if not val:
                return None
            s = str(val).strip()
            for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y%m%d"):
                try:
                    return datetime.strptime(s, fmt)
                except ValueError:
                    pass
            return None

        dt_from = _parse_filter_date(test_date_from)
        if dt_from:
            query = query.filter(func.coalesce(Lot.beginning_time, Lot.test_date) >= dt_from)
        dt_to = _parse_filter_date(test_date_to)
        if dt_to:
            query = query.filter(Lot.test_date < dt_to + timedelta(days=1))
    return query


def _collect_syl_over_ids(
    db: Session,
    ordered_query,
    fixed_session_id: Optional[int] = None,
    has_date_filter: bool = False,
) -> List[int]:
    """Scan an ordered MP-Yield scope, returning ids of rows whose applicable
    SYL session is exceeded."""
    all_sessions = db.query(MpYieldSylSession).all()
    if not all_sessions:
        return []

    session_prods = list({s.product_name.strip() for s in all_sessions if s.product_name})
    if not session_prods:
        return []

    candidate_q = ordered_query.filter(Lot.product_name.in_(session_prods))

    # If fixed session is requested, filter strictly to that session's product
    if fixed_session_id:
        target_s = next((s for s in all_sessions if s.id == fixed_session_id), None)
        if target_s and target_s.product_name:
            candidate_q = candidate_q.filter(Lot.product_name == target_s.product_name)

    # Prune candidates based on earliest possible relevant time
    earliest_times = [
        (s.setup_time.replace(tzinfo=None) - timedelta(days=183))
        for s in all_sessions
        if s.setup_time
    ]
    if earliest_times and not has_date_filter:
        earliest_time = min(earliest_times)
        candidate_q = candidate_q.filter(
            func.coalesce(Lot.beginning_time, Lot.test_date) >= earliest_time
        )

    session_map = _load_sessions_by_products(db, {(p or "").strip().lower() for p in session_prods})
    hit_ids: List[int] = []

    today_date = datetime.now(timezone.utc).date()

    step = 1500
    offset = 0
    while True:
        chunk = candidate_q.offset(offset).limit(step).all()
        if not chunk:
            break
        chunk_ids = [c.id for c in chunk]
        chunk_bin_rows = (
            db.query(BinSummary)
            .filter(BinSummary.lot_id.in_(chunk_ids))
            .all()
        )
        bins_by_lot: dict = {}
        for b in chunk_bin_rows:
            bins_by_lot.setdefault(b.lot_id, {})[b.bin_number] = b.count

        for lot in chunk:
            prod_key = (lot.product_name or "").strip().lower()
            sess = session_map.get(prod_key)
            if not sess:
                continue

            ref_time = lot.beginning_time or lot.test_date
            if ref_time and getattr(ref_time, "tzinfo", None) is not None:
                ref_time = ref_time.replace(tzinfo=None)

            # When no date filter is specified by user, default to showing from last session setup_time to today
            # (or 6 months prior if the only session was created today)
            if not has_date_filter and fixed_session_id is None and ref_time:
                last_sess = sess[-1]
                last_st = last_sess.setup_time
                if last_st and getattr(last_st, "tzinfo", None) is not None:
                    last_st = last_st.replace(tzinfo=None)
                if last_st:
                    if len(sess) == 1 and last_st.date() == today_date:
                        cutoff = last_st - timedelta(days=183)
                    else:
                        cutoff = last_st
                    if ref_time < cutoff:
                        continue

            res = _judge_lot_syl(lot, bins_by_lot.get(lot.id, {}), sess, fixed_session_id=fixed_session_id)
            if res and res.get("over"):
                hit_ids.append(lot.id)
        offset += step
    return hit_ids


@router.get("", response_model=LotListResponse)
def get_lots(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    filename: Optional[str] = None,
    product_name: Optional[str] = None,
    lot_id: Optional[str] = None,
    wafer_id: Optional[str] = None,
    program: Optional[str] = None,
    status: Optional[str] = None,
    data_type: Optional[str] = None,
    data_source: Optional[str] = None,
    test_machine: Optional[str] = None,
    osat_name: Optional[str] = None,
    osat_type: Optional[str] = None,
    tab_category: Optional[str] = None,
    test_date_from: Optional[str] = None,
    test_date_to: Optional[str] = None,
    upload_date_from: Optional[str] = None,
    upload_date_to: Optional[str] = None,
    grid_filters: Optional[str] = None,
):
    try:
        now = datetime.now(timezone.utc)
        from app.models.lot import DataSource

        query = db.query(Lot)
        if data_source == 'manual' and not tab_category:
            query = query.filter(Lot.user_id == current_user.id)
        
        query = query.filter(Lot.status != 'deleted')

        # Deduplicate summary files: only show the first wafer (minimum ID) for each unique summary filename
        representative_mp_yield_ids = (
            db.query(func.min(Lot.id))
            .filter(Lot.data_type == 'CP_Yield', Lot.status != 'deleted')
            .group_by(Lot.filename)
            .subquery()
        )
        query = query.filter(
            or_(
                Lot.data_type != 'CP_Yield',
                Lot.id.in_(representative_mp_yield_ids)
            )
        )

        if filename:
            query = query.filter(Lot.filename.ilike(f"%{filename}%"))
        if product_name:
            query = query.filter(Lot.product_name.ilike(f"%{product_name}%"))
        if lot_id:
            # Support multiple lot IDs separated by English or Chinese comma
            tokens = [t.strip() for t in lot_id.replace('，', ',').split(',') if t.strip()]
            if len(tokens) == 1:
                query = query.filter(Lot.lot_id.ilike(f"%{tokens[0]}%"))
            elif len(tokens) > 1:
                query = query.filter(or_(*[Lot.lot_id.ilike(f"%{t}%") for t in tokens]))
        if wafer_id:
            # Support multiple wafer IDs separated by English or Chinese comma
            tokens = [t.strip() for t in wafer_id.replace('，', ',').split(',') if t.strip()]
            if len(tokens) == 1:
                query = query.filter(Lot.wafer_id.ilike(f"%{tokens[0]}%"))
            elif len(tokens) > 1:
                query = query.filter(or_(*[Lot.wafer_id.ilike(f"%{t}%") for t in tokens]))
        if program:
            query = query.filter(Lot.program.ilike(f"%{program}%"))
        if status:
            query = query.filter(Lot.status == status)
        if data_type:
            query = query.filter(Lot.data_type == data_type)
        if data_source:
            query = query.filter(Lot.data_source == data_source)
        if test_machine:
            query = query.filter(Lot.test_machine == test_machine)
        if osat_name:
            if osat_name.upper() in ("HTKS", "HTJS", "KSHT"):
                query = query.filter(or_(
                    Lot.osat_name.ilike("%HTKS%"),
                    Lot.osat_name.ilike("%HTJS%"),
                    Lot.osat_name.ilike("%KSHT%")
                ))
            elif osat_name.lower() == "chipmore":
                query = query.filter(or_(Lot.osat_name.ilike(f"%{osat_name}%"), Lot.osat_name.is_(None)))
            else:
                query = query.filter(Lot.osat_name.ilike(f"%{osat_name}%"))
        # OSAT Tab 专用过滤：按 osat_config.data_type 过滤，而非 lot.data_type
        # 这样 QA 文件（data_type='QA'）也会出现在对应的 OSAT_CP/OSAT_FT Tab 中
        if osat_type:
            from app.models.osat_config import OsatConfig
            osat_names_for_type = []
            for r in db.query(OsatConfig.name).filter(OsatConfig.data_type == osat_type).all():
                name = r[0]
                osat_names_for_type.append(name)
                if '_' in name:
                    osat_names_for_type.append(name.split('_')[0])
            query = query.filter(
            Lot.osat_name.in_(osat_names_for_type)
        )

        if tab_category == 'ENG_DATA':
            query = query.filter(
                or_(Lot.osat_name == None, Lot.osat_name == ''),
                or_(Lot.data_type == None, Lot.data_type != 'CP_LOT'),
                or_(Lot.data_source != 'manual', Lot.user_id == current_user.id)
            )
        elif tab_category == 'OSAT_CP':
            query = query.filter(
                and_(Lot.osat_name != None, Lot.osat_name != ''),
                Lot.data_type.in_(['CP', 'CP_Yield'])
            )
        elif tab_category == 'OSAT_FT':
            query = query.filter(
                and_(Lot.osat_name != None, Lot.osat_name != ''),
                or_(Lot.data_type == None, ~Lot.data_type.in_(['CP', 'CP_Yield', 'CP_LOT']))
            )
        elif tab_category == 'CP_LOT':
            query = query.filter(Lot.data_type == 'CP_LOT')

        if test_date_from:
            query = query.filter(Lot.test_date >= datetime.strptime(test_date_from, "%Y-%m-%d"))
        if test_date_to:
            query = query.filter(Lot.test_date < datetime.strptime(test_date_to, "%Y-%m-%d") + timedelta(days=1))
        if upload_date_from:
            query = query.filter(Lot.upload_date >= datetime.strptime(upload_date_from, "%Y-%m-%d"))
        if upload_date_to:
            query = query.filter(Lot.upload_date < datetime.strptime(upload_date_to, "%Y-%m-%d") + timedelta(days=1))


        if grid_filters:
            import json
            try:
                gf = json.loads(grid_filters)
                for col_key, filter_info in gf.items():
                    if col_key == "total":
                        col_key = "die_count"
                    elif col_key == "pass":
                        col_key = "pass_count"
                        
                    filter_type = filter_info.get("filterType")
                    filter_val = filter_info.get("filter")
                    filter_type_cond = filter_info.get("type")
                    
                    if col_key == "yield_rate" and filter_val is not None:
                        try: filter_val = float(filter_val) / 100.0
                        except: pass
                        if filter_info.get("filterTo") is not None:
                            try: filter_info["filterTo"] = float(filter_info["filterTo"]) / 100.0
                            except: pass
                            
                    if col_key == "lot_id" and lot_id:
                        continue
                    if col_key == "wafer_id" and wafer_id:
                        continue
                    if hasattr(Lot, col_key):
                        col_attr = getattr(Lot, col_key)
                        if filter_type == "number":
                            if filter_type_cond == "equals":
                                query = query.filter(col_attr == filter_val)
                            elif filter_type_cond == "notEqual":
                                query = query.filter(col_attr != filter_val)
                            elif filter_type_cond == "lessThan":
                                query = query.filter(col_attr < filter_val)
                            elif filter_type_cond == "lessThanOrEqual":
                                query = query.filter(col_attr <= filter_val)
                            elif filter_type_cond == "greaterThan":
                                query = query.filter(col_attr > filter_val)
                            elif filter_type_cond == "greaterThanOrEqual":
                                query = query.filter(col_attr >= filter_val)
                            elif filter_type_cond == "inRange":
                                filter_to = filter_info.get("filterTo")
                                query = query.filter(col_attr >= filter_val, col_attr <= filter_to)
                        elif filter_type == "text":
                            if filter_type_cond == "contains":
                                if col_key in ("lot_id", "wafer_id") and any(c in str(filter_val) for c in (',', '，')):
                                    tokens = [t.strip() for t in str(filter_val).replace('，', ',').split(',') if t.strip()]
                                    if tokens:
                                        query = query.filter(or_(*[col_attr.ilike(f"%{t}%") for t in tokens]))
                                else:
                                    query = query.filter(col_attr.ilike(f"%{filter_val}%"))
                            elif filter_type_cond == "equals":
                                query = query.filter(col_attr == filter_val)
                            elif filter_type_cond == "startsWith":
                                query = query.filter(col_attr.ilike(f"{filter_val}%"))
                            elif filter_type_cond == "endsWith":
                                query = query.filter(col_attr.ilike(f"%{filter_val}"))
            except Exception as e:
                pass

        total = query.count()
        items = query.order_by(desc(Lot.upload_date)).offset(
            (page-1)*page_size
        ).limit(page_size).all()

        # 填充 osat_type：从 osat_config 读取每个 lot 所属 OSAT 的 CP/FT 分类
        # 这样前端可以按 osat_type 过滤 Tab，而不是按 lot.data_type
        from app.models.osat_config import OsatConfig
        osat_type_map = {}
        for name, dtype in db.query(OsatConfig.name, OsatConfig.data_type).all():
            osat_type_map[name] = dtype
            if '_' in name:
                osat_type_map[name.split('_')[0]] = dtype
                
        for item in items:
            if item.data_type == 'CP_LOS':
                item.osat_type = 'CP_LOT'
            elif item.osat_name and item.data_source == 'ftp':
                item.osat_type = osat_type_map.get(item.osat_name)
            else:
                item.osat_type = None

        return {
            "total": total,
            "items": items,
            "page": page,
            "page_size": page_size
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("")
def delete_lots(
    request: Request,
    data: dict = Body(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    import shutil
    ids = data.get("ids", [])
    deleted_count = 0
    from app.models.lot import DataSource

    for lot_id in ids:
        lot = db.query(Lot).filter(Lot.id == lot_id).first()
        if lot:
            # Permission check:
            # 1. FTP uploaded data can ONLY be deleted by admin
            if lot.data_source == DataSource.ftp:
                if current_user.role != 'admin':
                    continue
            # 2. Manual upload data: only the owner or admin can delete
            else:
                if current_user.role != 'admin' and lot.user_id != current_user.id:
                    continue

            # 1. Delete associated statistical summary records
            db.query(BinSummary).filter(BinSummary.lot_id == lot_id).delete()
            db.query(TestItem).filter(TestItem.lot_id == lot_id).delete()

            # 2. Delete physical storage files
            if lot.storage_path and os.path.exists(lot.storage_path):
                try:
                    if os.path.isdir(lot.storage_path):
                        shutil.rmtree(lot.storage_path)
                    else:
                        os.remove(lot.storage_path)
                except Exception as e:
                    print(f"Error deleting storage_path {lot.storage_path}: {e}")
            
            if lot.parquet_path and os.path.exists(lot.parquet_path):
                try:
                    os.remove(lot.parquet_path)
                except Exception as e:
                    print(f"Error deleting parquet_path {lot.parquet_path}: {e}")

            # 3. Synchronize FTP upload logs if FTP data was removed by admin
            if lot.data_source == DataSource.ftp and lot.ftp_path:
                from app.models.ftp_upload_log import FtpUploadLog
                deleted_logs = db.query(FtpUploadLog).filter(
                    FtpUploadLog.remote_path == lot.ftp_path
                ).delete()
                if deleted_logs:
                    print(f"[delete_lots] Cleared FTP upload log for ftp_path={lot.ftp_path!r}")

            # 4. Soft delete manual uploads or hard delete FTP records
            if lot.data_source == DataSource.manual:
                lot.status = 'deleted'
            else:
                db.delete(lot)
            deleted_count += 1
    
    db.commit()
    if deleted_count > 0:
        record_user_log(
            db=db,
            action="DELETE",
            target_type="LOT_DATA",
            target_name=f"{deleted_count} lot(s)",
            user=current_user,
            request=request,
            detail=f"Deleted {deleted_count} lots, IDs: {ids}",
        )
    return {"deleted": deleted_count}


class LotDisplayUpdate(BaseModel):
    filename: Optional[str] = None
    lot_id: Optional[str] = None
    wafer_id: Optional[str] = None
    data_type: Optional[str] = None
    test_machine: Optional[str] = None



@router.patch("/{lot_id}/display")
def update_lot_display(
    lot_id: int,
    data: LotDisplayUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot:
        raise HTTPException(status_code=404, detail="LOT not found")

    from app.models.lot import DataSource
    if lot.data_source == DataSource.ftp:
        if current_user.role not in ['admin', 'eng']:
            raise HTTPException(status_code=403, detail="Permission denied")
    elif current_user.role != 'admin' and lot.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Permission denied")

    updated_fields = {}
    for field in ("filename", "lot_id", "wafer_id", "data_type", "test_machine"):
        value = getattr(data, field)
        if value is None:
            continue
        normalized = value.strip()
        if field == "filename" and not normalized:
            raise HTTPException(status_code=400, detail="Display name cannot be empty")
        if field == "data_type" and normalized.upper() not in {"CP", "FT", "QA", "CP_YIELD", "FT_YIELD", "MP_YIELD"}:
            raise HTTPException(status_code=400, detail="Data Type 只能是 CP / FT / QA / CP_Yield / FT_Yield")
        if field == "data_type":
            normalized = normalized.upper()
        setattr(lot, field, normalized)
        updated_fields[field] = normalized

    if not updated_fields:
        raise HTTPException(status_code=400, detail="No fields to update")

    db.commit()
    db.refresh(lot)
    return {
        "id": lot.id,
        "filename": lot.filename,
        "lot_id": lot.lot_id,
        "wafer_id": lot.wafer_id,
        "data_type": lot.data_type,
        "test_machine": lot.test_machine,
    }


class MergeRequest(BaseModel):
    ids: List[int]
    new_name: str
    new_lot_id: str = ""
    new_wafer_id: str = ""


class MergeManyRequest(BaseModel):
    ids: List[int]
    new_name: str
    new_lot_id: str = ""
    new_wafer_id: str = ""

@router.post("/merge")
def merge_lots(data: MergeRequest, db: Session = Depends(get_db)):
    """
    合并多个LOT：
    1. 校验产品名一致
    2. 校验参数名完全一致
    3. 按 test_date 时序合并 parquet，坐标相同保留最后一次
    4. 重新计算统计，生成新 Lot 记录
    """
    import time
    t0 = time.time()
    import pandas as pd
    from datetime import timezone

    if len(data.ids) < 2:
        raise HTTPException(status_code=400, detail="至少选择2条记录")

    lots = db.query(Lot).filter(Lot.id.in_(data.ids)).all()
    if len(lots) != len(data.ids):
        raise HTTPException(status_code=404, detail="部分LOT不存在")

    # Identify STS8200 or STS8300 if test machine name or mp tester contains '8200' or '8300'
    for lot in lots:
        if lot.test_machine:
            if "8200" in lot.test_machine:
                lot.test_machine = "STS8200"
            elif "8300" in lot.test_machine:
                lot.test_machine = "STS8300"
        if lot.mp_tester:
            if "8200" in lot.mp_tester:
                lot.mp_tester = "STS8200"
            elif "8300" in lot.mp_tester:
                lot.mp_tester = "STS8300"

    # 按 test_date 排序，测试时间早的数据在前；缺失时用 beginning_time/upload_date 兜底。
    lots.sort(key=lambda l: l.test_date or l.beginning_time or l.upload_date or datetime.min)
    print(f"[merge] 合并顺序: {[l.filename for l in lots]}")

    # 1. 校验产品名一致
    def _lot_start_time(lot: Lot):
        return lot.beginning_time or lot.test_date or lot.upload_date or datetime.min

    def _lot_end_time(lot: Lot):
        return lot.ending_time or lot.test_date or lot.beginning_time or lot.upload_date

    # 校验所选 LOT 记录的晶圆编号是否一致
    wafer_ids = set(l.wafer_id.strip() if l.wafer_id else "" for l in lots)
    if len(wafer_ids) > 1:
        raise HTTPException(status_code=400, detail="所选数据的晶圆编号不一致，无法合并")

    lots.sort(key=_lot_start_time)
    merged_beginning_time = min(
        (t for t in (_lot_start_time(lot) for lot in lots) if t),
        default=None,
    )
    last_lot = lots[-1]
    merged_ending_time = _lot_end_time(last_lot)
    print(f"[merge] order: {[l.filename for l in lots]}")

    product_names = set(l.product_name for l in lots if l.product_name)
    if len(product_names) > 1:
        raise HTTPException(status_code=400, detail=f"产品名不一致，无法合并: {product_names}")

    # 2. 读取所有 parquet，校验参数名
    dfs = []
    param_names_list = []
    for lot in lots:
        if not lot.parquet_path or not os.path.exists(lot.parquet_path):
            raise HTTPException(status_code=400, detail=f"LOT {lot.id} 数据文件不存在，无法合并")
        df = pd.read_parquet(lot.parquet_path)
        # 非测试参数列
        meta_cols = {'SITE_NUM', 'SOFT_BIN', 'HARD_BIN', 'X_COORD', 'Y_COORD', 'DIE_ID', 'PART_ID', 'SERIES'}
        param_cols = [c for c in df.columns if c not in meta_cols]
        param_names_list.append(set(param_cols))
        dfs.append(df)

    # 校验参数名一一对应
    ref_params = param_names_list[0]
    for i, pset in enumerate(param_names_list[1:], 1):
        if pset != ref_params:
            diff = ref_params.symmetric_difference(pset)
            raise HTTPException(status_code=400, detail=f"参数名不一致，差异项: {diff}")

    # 3. 按时序拼接，坐标去重保留最后一次
    merged_df = pd.concat(dfs, ignore_index=True)

    has_coords = (
        'X_COORD' in merged_df.columns and
        'Y_COORD' in merged_df.columns and
        merged_df['X_COORD'].notna().any() and
        ((merged_df['X_COORD'] != 0) | (merged_df['Y_COORD'] != 0)).any()
    )

    # if has_coords:
    #     # 注意：此处不应进行去重，应保留所有重复坐标的数据行。
    #     # 因为后续调用 save_stats_to_db 时，它会根据 DataFrame 的顺序自动处理 Original（first）和 Final（last + ever pass）。
    #     # 如果在这里提前去重，会丢失 Original 数据，导致合并后的 Original 和 Final 数据完全一致。
    #     pass

    # 4. 保存新 parquet
    parquet_dir = os.path.join(UPLOAD_DIR, 'parquet')
    os.makedirs(parquet_dir, exist_ok=True)

    # 先建 Lot 记录拿到 id
    ref_lot = lots[0]
    new_lot = Lot(
        filename=data.new_name,
        product_name=ref_lot.product_name,
        lot_id=data.new_lot_id or ref_lot.lot_id,
        wafer_id=data.new_wafer_id or ref_lot.wafer_id,
        program=ref_lot.program,
        test_machine=ref_lot.test_machine,
        handler=ref_lot.handler,
        data_type='CP' if has_coords else 'FT',
        test_date=merged_beginning_time or ref_lot.test_date,
        beginning_time=merged_beginning_time,
        ending_time=merged_ending_time,
        status='processing',
        data_source='manual',
        storage_type='local',
        upload_date=datetime.now(timezone.utc),
    )
    db.add(new_lot)
    db.commit()
    db.refresh(new_lot)

    parquet_path = os.path.join(parquet_dir, f"lot_{new_lot.id}.parquet")
    merged_df.to_parquet(parquet_path, index=False)
    new_lot.parquet_path = parquet_path
    db.commit()

    # 5. 重新计算统计
    try:
        from app.services.parsers.base import ParsedData
        from app.services.stats import save_stats_to_db

        # 从第一个 lot 的 TestItem 重建 param 元数据
        ref_items = db.query(TestItem).filter(
            TestItem.lot_id == ref_lot.id,
            TestItem.site == 0
        ).order_by(TestItem.item_number).all()

        meta_cols_set = {'SITE_NUM', 'SOFT_BIN', 'HARD_BIN', 'X_COORD', 'Y_COORD', 'DIE_ID', 'PART_ID', 'SERIES'}
        param_names = [it.item_name for it in ref_items]
        param_ll = {it.item_name: it.lower_limit for it in ref_items}
        param_ul = {it.item_name: it.upper_limit for it in ref_items}
        param_units = {it.item_name: it.unit for it in ref_items}

        # Merge real bin names from all source LOTs for the combined LOT.
        def is_default_bin_name(bin_number: int, bin_name: str | None) -> bool:
            if int(bin_number) == 4:
                return False
            name = (bin_name or '').strip()
            return not name or name.lower() == f'bin{int(bin_number)}'.lower()

        bin_name_votes = {}
        bin_name_order = {}
        for order_idx, src_lot in enumerate(lots):
            bin_rows = db.query(BinSummary).filter(
                BinSummary.lot_id == src_lot.id,
                BinSummary.site == 0,
                BinSummary.data_range == 'final'
            ).all()
            for b in bin_rows:
                if is_default_bin_name(b.bin_number, b.bin_name):
                    continue
                key = int(b.bin_number)
                name = str(b.bin_name).strip()
                bin_name_votes.setdefault(key, {})
                bin_name_votes[key][name] = bin_name_votes[key].get(name, 0) + 1
                bin_name_order[(key, name)] = order_idx

        bin_definitions = {}
        bin_definitions[4] = {'name': 'QA'}
        for bin_number, votes in bin_name_votes.items():
            if int(bin_number) == 4:
                continue
            best_name = max(
                votes.keys(),
                key=lambda name: (votes[name], bin_name_order.get((bin_number, name), -1))
            )
            bin_definitions[bin_number] = {'name': best_name}

        for bin_number in sorted(pd.to_numeric(merged_df['SOFT_BIN'], errors='coerce').dropna().astype(int).unique()):
            bin_definitions.setdefault(int(bin_number), {'name': f'Bin{int(bin_number)}'})

        parsed = ParsedData(
            data=merged_df,
            param_names=param_names,
            param_ll=param_ll,
            param_ul=param_ul,
            param_units=param_units,
            bin_definitions=bin_definitions,
        )

        PASS_BINS = [1, 2]
        save_stats_to_db(new_lot, parsed, db, PASS_BINS)

        new_lot.status = 'processed'
        new_lot.finish_date = datetime.now(timezone.utc)
        elapsed = max(1, int(time.time() - t0))
        new_lot.test_stage = f"{elapsed}S"
        db.commit()
    except Exception as e:
        import traceback
        traceback.print_exc()
        new_lot.status = 'failed'
        db.commit()
        raise HTTPException(status_code=500, detail=f"合并统计失败: {e}")

    return {"id": new_lot.id, "filename": new_lot.filename, "status": new_lot.status}


@router.post("/merge_many")
def merge_many_lots(data: MergeManyRequest, db: Session = Depends(get_db)):
    import time
    t0 = time.time()
    import pandas as pd
    from datetime import timezone

    if len(data.ids) < 2:
        raise HTTPException(status_code=400, detail="至少选择2条记录")

    lots = db.query(Lot).filter(Lot.id.in_(data.ids)).all()
    if len(lots) != len(data.ids):
        raise HTTPException(status_code=404, detail="部分LOT不存在")

    # Identify STS8200 or STS8300 if test machine name or mp tester contains '8200' or '8300'
    for lot in lots:
        if lot.test_machine:
            if "8200" in lot.test_machine:
                lot.test_machine = "STS8200"
            elif "8300" in lot.test_machine:
                lot.test_machine = "STS8300"
        if lot.mp_tester:
            if "8200" in lot.mp_tester:
                lot.mp_tester = "STS8200"
            elif "8300" in lot.mp_tester:
                lot.mp_tester = "STS8300"

    lots.sort(key=lambda l: l.test_date or l.beginning_time or l.upload_date or datetime.min)

    product_names = set(l.product_name for l in lots if l.product_name)
    if len(product_names) > 1:
        raise HTTPException(status_code=400, detail=f"产品名不一致，无法合并: {product_names}")

    dfs = []
    param_meta_by_name: dict[str, dict] = {}
    ref_param_order: list[str] = []
    for idx, lot in enumerate(lots):
        if not lot.parquet_path or not os.path.exists(lot.parquet_path):
            raise HTTPException(status_code=400, detail=f"LOT {lot.id} 数据文件不存在，无法合并")
        df = pd.read_parquet(lot.parquet_path)
        meta_cols = {'SITE_NUM', 'SOFT_BIN', 'HARD_BIN', 'X_COORD', 'Y_COORD', 'DIE_ID', 'PART_ID', 'SERIES'}
        param_cols = [c for c in df.columns if c not in meta_cols]
        if not param_cols:
            raise HTTPException(status_code=400, detail=f"LOT {lot.id} 没有可合并的测试项")

        ref_items = db.query(TestItem).filter(
            TestItem.lot_id == lot.id,
            TestItem.site == 0
        ).order_by(TestItem.item_number).all()
        if not ref_items:
            raise HTTPException(status_code=400, detail=f"LOT {lot.id} 没有测试项定义")
        current_param_names = [it.item_name for it in ref_items]
        if idx == 0:
            ref_param_order = list(current_param_names)
        else:
            for item in current_param_names:
                if item not in ref_param_order:
                    idx_pos = current_param_names.index(item)
                    inserted = False
                    for i in range(idx_pos - 1, -1, -1):
                        prev_item = current_param_names[i]
                        if prev_item in ref_param_order:
                            insert_idx = ref_param_order.index(prev_item) + 1
                            ref_param_order.insert(insert_idx, item)
                            inserted = True
                            break
                    if not inserted:
                        for i in range(idx_pos + 1, len(current_param_names)):
                            next_item = current_param_names[i]
                            if next_item in ref_param_order:
                                insert_idx = ref_param_order.index(next_item)
                                ref_param_order.insert(insert_idx, item)
                                inserted = True
                                break
                    if not inserted:
                        ref_param_order.append(item)
        for it in ref_items:
            param_meta_by_name.setdefault(it.item_name, {
                'lower_limit': it.lower_limit,
                'upper_limit': it.upper_limit,
                'unit': it.unit,
            })

        # 允许 1000 项和 1200 项合并：按 Param Name 对齐，缺失项补空
        aligned_df = pd.DataFrame(index=df.index)
        for pname in ref_param_order:
            if pname in df.columns:
                aligned_df[pname] = df[pname]
            else:
                aligned_df[pname] = None

        # 保留坐标与 bin 等信息在原始 parquet 中；这里仅做测试项拼接统计
        for col in meta_cols:
            if col in df.columns:
                aligned_df[col] = df[col]
        dfs.append(aligned_df)

    merged_df = pd.concat(dfs, ignore_index=True, sort=False)
    for col in ['X_COORD', 'Y_COORD', 'DIE_ID', 'PART_ID', 'SERIES']:
        if col in merged_df.columns:
            merged_df[col] = None

    ref_lot = lots[0]
    merged_beginning_time = min(
        (t for t in (l.beginning_time or l.test_date or l.upload_date for l in lots) if t),
        default=None,
    )
    merged_ending_time = max(
        (t for t in (l.ending_time or l.test_date or l.upload_date for l in lots) if t),
        default=None,
    )

    product_name = ref_lot.product_name
    lot_ids = list(dict.fromkeys(l.lot_id for l in lots if l.lot_id))
    lot_str = "_".join(lot_ids)
    date_suffix = datetime.now().strftime("%Y%m%d%H%M")
    dt_str = 'FT'
    constructed_filename = f"Merged_{product_name}_{lot_str}_{dt_str}_{date_suffix}.parquet"

    new_lot = Lot(
        filename=constructed_filename,
        product_name=ref_lot.product_name,
        lot_id=data.new_lot_id or ref_lot.lot_id,
        wafer_id=data.new_wafer_id or ref_lot.wafer_id,
        program=ref_lot.program,
        test_machine=ref_lot.test_machine,
        handler=ref_lot.handler,
        data_type='FT',
        test_date=merged_beginning_time or ref_lot.test_date,
        beginning_time=merged_beginning_time,
        ending_time=merged_ending_time,
        status='processing',
        data_source='manual',
        storage_type='local',
        upload_date=datetime.now(timezone.utc),
    )
    db.add(new_lot)
    db.commit()
    db.refresh(new_lot)

    parquet_dir = os.path.join(UPLOAD_DIR, 'parquet')
    os.makedirs(parquet_dir, exist_ok=True)
    parquet_path = os.path.join(parquet_dir, f"lot_{new_lot.id}.parquet")
    merged_df.to_parquet(parquet_path, index=False)
    new_lot.parquet_path = parquet_path
    db.commit()

    try:
        from app.services.parsers.base import ParsedData
        from app.services.stats import save_stats_to_db

        param_names = [p for p in ref_param_order if p in param_meta_by_name]
        param_ll = {k: v['lower_limit'] for k, v in param_meta_by_name.items() if k in param_names}
        param_ul = {k: v['upper_limit'] for k, v in param_meta_by_name.items() if k in param_names}
        param_units = {k: v['unit'] for k, v in param_meta_by_name.items() if k in param_names}
        parsed = ParsedData(
            data=merged_df,
            param_names=param_names,
            param_ll=param_ll,
            param_ul=param_ul,
            param_units=param_units,
            bin_definitions={},
        )
        PASS_BINS = [1, 2]
        save_stats_to_db(new_lot, parsed, db, PASS_BINS)
        new_lot.status = 'processed'
        new_lot.finish_date = datetime.now(timezone.utc)
        elapsed = max(1, int(time.time() - t0))
        new_lot.test_stage = f"{elapsed}S"
        db.commit()
    except Exception as e:
        import traceback
        traceback.print_exc()
        new_lot.status = 'failed'
        db.commit()
        raise HTTPException(status_code=500, detail=f"合多统计失败: {e}")

    return {"id": new_lot.id, "filename": new_lot.filename, "status": new_lot.status}


class DownloadRequest(BaseModel):
    ids: List[int]


@router.post("/download")
def download_lots(
    data: DownloadRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    下载选中LOT的原始数据文件。
    - 单条且原始文件为ZIP时，直接返回原ZIP不再套包。
    - 其他情况（单条CSV或多条）打包为ZIP返回。
    """
    ids = data.ids
    if not ids:
        raise HTTPException(status_code=400, detail="未选择任何记录")

    lots = db.query(Lot).filter(Lot.id.in_(ids)).all()
    if not lots:
        raise HTTPException(status_code=404, detail="选中的记录不存在")

    # 单条且原始文件是ZIP，直接返回原文件
    if len(lots) == 1:
        lot = lots[0]
        file_path = lot.storage_path
        if file_path and not os.path.exists(file_path):
            if file_path.startswith('/app/uploads/'):
                alt_path = file_path.replace('/app/uploads/', '/data/ATE_DATA/uploads/')
                if os.path.exists(alt_path):
                    file_path = alt_path
        if not file_path or not os.path.exists(file_path):
            raise HTTPException(status_code=404, detail="选中的记录文件不存在或已丢失")

        download_name = lot.filename or os.path.basename(file_path)
        if not download_name.lower().endswith('.zip'):
            download_name = download_name + '.zip'

        record_user_log(
            db=db,
            action="DOWNLOAD",
            target_type="LOT_DATA",
            target_name=download_name,
            user=current_user,
            request=request,
            detail=f"Downloaded raw data for lot {lot.id} ({download_name})",
        )

        from urllib.parse import quote
        encoded_name = quote(download_name)
        disposition = f"attachment; filename=\"{download_name}\"; filename*=UTF-8''{encoded_name}"

        if file_path.lower().endswith('.zip'):
            return FileResponse(
                file_path,
                media_type="application/zip",
                headers={"Content-Disposition": disposition}
            )

        single_buffer = io.BytesIO()
        with zipfile.ZipFile(single_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(file_path, os.path.basename(file_path))
        single_buffer.seek(0)
        return StreamingResponse(
            single_buffer,
            media_type="application/zip",
            headers={"Content-Disposition": disposition}
        )

    # 准备ZIP文件（内存流）
    zip_buffer = io.BytesIO()
    added_files = []
    missing_files = []

    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for lot in lots:
            file_path = lot.storage_path
            if not file_path or not os.path.exists(file_path):
                missing_files.append(lot.filename)
                continue

            # 使用原始文件名，若重名则加lot_id前缀区分
            arcname = os.path.basename(file_path)
            # 如果存储的文件是 ZIP，但数据库中的文件名不是以 .zip 结尾，将其后缀改为 .zip
            if file_path.lower().endswith('.zip') and not arcname.lower().endswith('.zip'):
                arcname = os.path.splitext(arcname)[0] + '.zip'

            # 检查ZIP中是否已存在同名文件
            existing_names = [info.filename for info in zf.infolist()]
            if arcname in existing_names:
                arcname = f"lot_{lot.id}_{arcname}"

            zf.write(file_path, arcname)
            added_files.append(arcname)

    if not added_files:
        raise HTTPException(status_code=404, detail="所有选中记录的文件均不存在或已丢失")

    zip_buffer.seek(0)
    from zoneinfo import ZoneInfo
    timestamp = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%m%d%H%M%S")
    zip_filename = f"ATE_DATA_{timestamp}.zip"

    record_user_log(
        db=db,
        action="DOWNLOAD",
        target_type="LOT_DATA",
        target_name=zip_filename,
        user=current_user,
        request=request,
        detail=f"Downloaded batch {len(lots)} lots in ZIP archive ({zip_filename})",
    )

    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{zip_filename}"'}
    )


class MergeCpLotRequest(BaseModel):
    lot_id: str
    product_name: str


@router.post("/merge-cp-lot")
def merge_cp_lot(data: MergeCpLotRequest, db: Session = Depends(get_db)):
    import time
    t0 = time.time()
    import pandas as pd
    from datetime import timezone

    lot_id = data.lot_id.strip()
    product_name = data.product_name.strip()

    # 1. 找出该 LOT 所有的有效 Wafer 数据记录（排除 QA 且排除 CP_LOT 以防递归）
    wafers_query = db.query(Lot).filter(
        Lot.lot_id == lot_id,
        Lot.product_name == product_name,
        Lot.data_type != 'QA',
        Lot.data_type != 'CP_LOT',
        Lot.status == 'processed'
    ).all()

    if not wafers_query:
        raise HTTPException(status_code=400, detail=f"批号 {lot_id} 下没有可合并的 Wafer 数据记录")

    # Identify STS8200 or STS8300 if test machine name or mp tester contains '8200' or '8300'
    for w in wafers_query:
        if w.test_machine:
            if "8200" in w.test_machine:
                w.test_machine = "STS8200"
            elif "8300" in w.test_machine:
                w.test_machine = "STS8300"
        if w.mp_tester:
            if "8200" in w.mp_tester:
                w.mp_tester = "STS8200"
            elif "8300" in w.mp_tester:
                w.mp_tester = "STS8300"

    # 文件名去重
    seen_filenames = set()
    unique_wafers = []
    for w in sorted(wafers_query, key=lambda x: x.id):
        if w.filename not in seen_filenames:
            seen_filenames.add(w.filename)
            unique_wafers.append(w)

    # 按 Wafer ID 分组
    wafers_by_id = {}
    for w in unique_wafers:
        if w.wafer_id:
            w_id = w.wafer_id.strip()
            try:
                w_id = str(int(w_id))
            except ValueError:
                pass
            wafers_by_id.setdefault(w_id, []).append(w)

    if not wafers_by_id:
        raise HTTPException(status_code=400, detail="未找到有效的 Wafer ID 信息")

    sorted_wafer_keys = sorted(wafers_by_id.keys(), key=lambda x: int(x) if x.isdigit() else 999)

    # 格式化 Wafer ID 范围
    def format_wafer_ranges(wafer_ids: list[str]) -> str:
        nums = []
        non_nums = []
        for x in wafer_ids:
            if x.isdigit():
                nums.append(int(x))
            else:
                non_nums.append(x)
        nums.sort()

        ranges = []
        if nums:
            unique_nums = sorted(list(set(nums)))
            start = unique_nums[0]
            prev = unique_nums[0]
            for i in range(1, len(unique_nums)):
                cur = unique_nums[i]
                if cur == prev + 1:
                    prev = cur
                else:
                    if start == prev:
                        ranges.append(str(start))
                    else:
                        ranges.append(f"{start}-{prev}")
                    start = cur
                    prev = cur
            if start == prev:
                ranges.append(str(start))
            else:
                ranges.append(f"{start}-{prev}")
        ranges.extend(non_nums)
        return ",".join(ranges)

    wafer_range_str = format_wafer_ranges(sorted_wafer_keys)

    # 2. 单片合并及全局坐标抹除
    param_meta_by_name: dict[str, dict] = {}
    ref_param_order: list[str] = []
    wafer_dfs = []

    for w_id in sorted_wafer_keys:
        w_list = wafers_by_id[w_id]
        w_list.sort(key=lambda l: l.test_date or l.beginning_time or l.upload_date or datetime.min)

        single_wafer_dfs = []
        for lot in w_list:
            if not lot.parquet_path or not os.path.exists(lot.parquet_path):
                continue
            df = pd.read_parquet(lot.parquet_path)

            ref_items = db.query(TestItem).filter(
                TestItem.lot_id == lot.id,
                TestItem.site == 0
            ).order_by(TestItem.item_number).all()

            if ref_items:
                current_param_names = [it.item_name for it in ref_items]
                if not ref_param_order:
                    ref_param_order = list(current_param_names)
                else:
                    for item in current_param_names:
                        if item not in ref_param_order:
                            idx = current_param_names.index(item)
                            inserted = False
                            for i in range(idx - 1, -1, -1):
                                prev_item = current_param_names[i]
                                if prev_item in ref_param_order:
                                    insert_idx = ref_param_order.index(prev_item) + 1
                                    ref_param_order.insert(insert_idx, item)
                                    inserted = True
                                    break
                            if not inserted:
                                for i in range(idx + 1, len(current_param_names)):
                                    next_item = current_param_names[i]
                                    if next_item in ref_param_order:
                                        insert_idx = ref_param_order.index(next_item)
                                        ref_param_order.insert(insert_idx, item)
                                        inserted = True
                                        break
                            if not inserted:
                                ref_param_order.append(item)
                for it in ref_items:
                    param_meta_by_name.setdefault(it.item_name, {
                        'lower_limit': it.lower_limit,
                        'upper_limit': it.upper_limit,
                        'unit': it.unit,
                    })

            single_wafer_dfs.append(df)

        if not single_wafer_dfs:
            continue

        wafer_df = pd.concat(single_wafer_dfs, ignore_index=True, sort=False)

        if 'X_COORD' in wafer_df.columns and 'Y_COORD' in wafer_df.columns:
            wafer_df = wafer_df.dropna(subset=['X_COORD', 'Y_COORD'])
            wafer_df = wafer_df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')

        # 抹掉坐标与标识信息
        for col in ['X_COORD', 'Y_COORD', 'DIE_ID', 'PART_ID', 'SERIES']:
            if col in wafer_df.columns:
                wafer_df[col] = None

        wafer_dfs.append(wafer_df)

    if not wafer_dfs:
        raise HTTPException(status_code=400, detail="合并失败：未找到任何可用的测试项数据")

    # 对齐所有测试项并合并
    aligned_dfs = []
    meta_cols = {'SITE_NUM', 'SOFT_BIN', 'HARD_BIN', 'X_COORD', 'Y_COORD', 'DIE_ID', 'PART_ID', 'SERIES'}
    for df in wafer_dfs:
        aligned_df = pd.DataFrame(index=df.index)
        for pname in ref_param_order:
            if pname in df.columns:
                aligned_df[pname] = df[pname]
            else:
                aligned_df[pname] = None
        for col in meta_cols:
            if col in df.columns:
                aligned_df[col] = df[col]
            else:
                aligned_df[col] = None
        aligned_dfs.append(aligned_df)

    merged_df = pd.concat(aligned_dfs, ignore_index=True, sort=False)

    # 3. 检查并覆盖更新现存的 CP_LOT 记录
    existing_cp_lot = db.query(Lot).filter(
        Lot.lot_id == lot_id,
        Lot.product_name == product_name,
        Lot.data_type == 'CP_LOT'
    ).first()

    if existing_cp_lot:
        if existing_cp_lot.parquet_path and os.path.exists(existing_cp_lot.parquet_path):
            try:
                os.remove(existing_cp_lot.parquet_path)
            except Exception:
                pass
        db.query(BinSummary).filter(BinSummary.lot_id == existing_cp_lot.id).delete()
        db.query(TestItem).filter(TestItem.lot_id == existing_cp_lot.id).delete()
        db.delete(existing_cp_lot)
        db.commit()

    # Sort all unique wafers by test time to find the last program
    sorted_by_time = sorted(
        unique_wafers,
        key=lambda l: l.test_date or l.ending_time or l.beginning_time or l.upload_date or datetime.min
    )
    latest_wafer_record = sorted_by_time[-1]
    latest_program = latest_wafer_record.program

    ref_lot = unique_wafers[0]
    merged_beginning_time = min(
        (t for t in (l.beginning_time or l.test_date or l.upload_date for l in unique_wafers) if t),
        default=None,
    )
    merged_ending_time = max(
        (t for t in (l.ending_time or l.test_date or l.upload_date for l in unique_wafers) if t),
        default=None,
    )

    date_suffix = datetime.now().strftime("%Y%m%d%H%M")
    constructed_filename = f"Merged_{product_name}_{lot_id}_CP_LOT_{date_suffix}.parquet"

    new_lot = Lot(
        filename=constructed_filename,
        product_name=product_name,
        lot_id=lot_id,
        wafer_id=wafer_range_str,
        program=latest_program,
        test_machine=ref_lot.test_machine,
        handler=ref_lot.handler,
        data_type='CP_LOT',
        test_date=merged_ending_time or ref_lot.test_date,
        beginning_time=merged_beginning_time,
        ending_time=merged_ending_time,
        status='processing',
        data_source='manual',
        storage_type='local',
        upload_date=datetime.now(timezone.utc),
        osat_name=ref_lot.osat_name,
    )
    db.add(new_lot)
    db.commit()
    db.refresh(new_lot)

    parquet_dir = os.path.join(UPLOAD_DIR, 'parquet')
    os.makedirs(parquet_dir, exist_ok=True)
    parquet_path = os.path.join(parquet_dir, f"lot_{new_lot.id}.parquet")
    merged_df.to_parquet(parquet_path, index=False)
    new_lot.parquet_path = parquet_path
    db.commit()

    try:
        from app.services.parsers.base import ParsedData
        from app.services.stats import save_stats_to_db

        param_names = [p for p in ref_param_order if p in param_meta_by_name]
        param_ll = {k: v['lower_limit'] for k, v in param_meta_by_name.items() if k in param_names}
        param_ul = {k: v['upper_limit'] for k, v in param_meta_by_name.items() if k in param_names}
        param_units = {k: v['unit'] for k, v in param_meta_by_name.items() if k in param_names}

        parsed = ParsedData(
            data=merged_df,
            param_names=param_names,
            param_ll=param_ll,
            param_ul=param_ul,
            param_units=param_units,
            bin_definitions={},
        )
        PASS_BINS = [1, 2]
        save_stats_to_db(new_lot, parsed, db, PASS_BINS)
        new_lot.status = 'processed'
        new_lot.finish_date = datetime.now(timezone.utc)
        elapsed = max(1, int(time.time() - t0))
        new_lot.test_stage = f"{elapsed}S"
        db.commit()
    except Exception as e:
        import traceback
        traceback.print_exc()
        new_lot.status = 'failed'
        db.commit()
        raise HTTPException(status_code=500, detail=f"CP_LOT 合并统计计算失败: {e}")

    return {"id": new_lot.id, "filename": new_lot.filename, "status": new_lot.status}

@router.get("/osats/names")
def get_distinct_osat_names(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get all distinct OSAT base names for the data list page filter.
    Extracts the prefix before '_' (e.g. UCD_FT, UCD_CP -> UCD) and preserves historical names (never decreases).
    """
    try:
        from app.models.osat_config import OsatConfig

        lot_osats = db.query(Lot.osat_name).filter(Lot.osat_name.isnot(None)).distinct().all()
        config_osats = db.query(OsatConfig.name).filter(OsatConfig.name.isnot(None)).distinct().all()

        raw_names = [r[0] for r in lot_osats if r[0] and str(r[0]).strip()] + \
                    [r[0] for r in config_osats if r[0] and str(r[0]).strip()]

        extracted = set()
        for raw in raw_names:
            base_name = str(raw).split('_')[0].strip()
            if base_name:
                # Merge HTKS, HTJS, KSHT into HTKS
                if base_name.upper() in ("HTKS", "HTJS", "KSHT"):
                    base_name = "HTKS"
                extracted.add(base_name)

        # Historical default OSAT names to ensure the list never decreases
        defaults = ["Chipmore", "HTKS", "LBS", "UCD"]
        for d in defaults:
            extracted.add(d)

        return sorted(list(extracted), key=lambda x: x.upper())
    except Exception as e:
        return ["Chipmore", "HTKS", "LBS", "UCD"]
