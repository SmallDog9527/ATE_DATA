from fastapi import APIRouter, Depends, Query, HTTPException, Body, Request
from sqlalchemy.orm import Session
from sqlalchemy import and_
from typing import Optional, List
from fastapi.responses import StreamingResponse, FileResponse
import io
import os
from urllib.parse import quote
from pydantic import BaseModel
import pandas as pd
import numpy as np
from app.core.database import get_db
from app.models.user import User
from app.models.test_item import TestItem
from app.models.bin_summary import BinSummary
from app.models.lot import Lot
from app.models.program_bin_name import ProgramBinName
from app.models.idle_check_config import IdleCheckConfig
from app.schemas.idle_check import IdleCheckConfigCreate
from fastapi import BackgroundTasks
import uuid
import time
import math
import threading

# matplotlib 非线程安全, 多任务并发导出时串行化绘图
_plot_lock = threading.Lock()
from datetime import datetime, timedelta, timezone
from app.core.config import settings
from app.api.deps import get_current_user
from app.services.user_log_service import record_user_log

UPLOAD_DIR = os.path.expanduser(settings.UPLOAD_DIR)
PERSIST_EXPORT_DIR = os.path.join(os.path.dirname(UPLOAD_DIR), "export_results")
CUSTOM_LIMITS_DIR = os.path.join(os.path.dirname(UPLOAD_DIR), "custom_limits")
ITEM_COMMENTS_DIR = os.path.join(os.path.dirname(UPLOAD_DIR), "item_comments")
AI_ANALYSIS_DIR = os.path.join(os.path.dirname(UPLOAD_DIR), "ai_analysis")

router = APIRouter(prefix="/analysis", tags=["analysis"])

# Global storage for export task status
export_tasks = {}
EXPORT_RESULT_DIR = PERSIST_EXPORT_DIR
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(EXPORT_RESULT_DIR, exist_ok=True)
os.makedirs(CUSTOM_LIMITS_DIR, exist_ok=True)
os.makedirs(ITEM_COMMENTS_DIR, exist_ok=True)
os.makedirs(AI_ANALYSIS_DIR, exist_ok=True)

@router.get("/lot/{lot_id}/items_summary")
def get_test_items_summary(
    lot_id: int,
    filter_type: str = Query("all"),
    sigma: float = Query(3.0),
    data_range: str = Query("final"),
    db: Session = Depends(get_db),
):
    """根据过滤器计算所有参数的统计数据"""
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot:
        raise HTTPException(status_code=404, detail="Data not found")

    # Load saved item comments if available
    saved_comments = {}
    comments_filepath = os.path.join(ITEM_COMMENTS_DIR, f"lot_{lot_id}.json")
    if os.path.exists(comments_filepath):
        try:
            with open(comments_filepath, "r", encoding="utf-8") as f:
                saved_comments = json.load(f) or {}
        except Exception:
            saved_comments = {}

    has_parquet = bool(lot.parquet_path and os.path.exists(lot.parquet_path))

    # Fallback to database test_items if parquet file is missing on disk
    if not has_parquet:
        items_all = db.query(TestItem).filter(TestItem.lot_id == lot_id).order_by(TestItem.item_number, TestItem.site).all()
        if not items_all:
            return []
        grouped = {}
        for it in items_all:
            if it.item_number not in grouped:
                grouped[it.item_number] = {
                    "id": it.id,
                    "item_number": it.item_number,
                    "item_name": it.item_name,
                    "first_fail_bin": None,
                    "unit": it.unit,
                    "lower_limit": it.lower_limit,
                    "upper_limit": it.upper_limit,
                    "exec_qty": 0,
                    "fail_count": 0,
                    "fail_rate": 0.0,
                    "yield_rate": 1.0,
                    "mean": None,
                    "stdev": None,
                    "min_val": None,
                    "max_val": None,
                    "cpu": None,
                    "cpl": None,
                    "cpk": None,
                    "comment": saved_comments.get(it.item_name, "") if isinstance(saved_comments, dict) else "",
                }
            if it.site == 0:
                grouped[it.item_number].update({
                    "id": it.id,
                    "unit": it.unit,
                    "lower_limit": it.lower_limit,
                    "upper_limit": it.upper_limit,
                    "exec_qty": it.exec_qty or 0,
                    "fail_count": it.fail_count or 0,
                    "fail_rate": it.fail_rate or 0.0,
                    "yield_rate": it.yield_rate if it.yield_rate is not None else 1.0,
                    "mean": it.mean,
                    "stdev": it.stdev,
                    "min_val": it.min_val,
                    "max_val": it.max_val,
                    "cpu": it.cpu,
                    "cpl": it.cpl,
                    "cpk": it.cpk,
                    "comment": saved_comments.get(it.item_name, "") if isinstance(saved_comments, dict) else "",
                })
            else:
                grouped[it.item_number][f"mean_s{it.site}"] = it.mean
        return list(grouped.values())

    try:
        df = pd.read_parquet(lot.parquet_path)
    except Exception as e:
        print(f"[get_test_items_summary] Warning: failed to read parquet {lot.parquet_path}: {e}, falling back to DB")
        items_all = db.query(TestItem).filter(TestItem.lot_id == lot_id).order_by(TestItem.item_number, TestItem.site).all()
        if not items_all:
            return []
        grouped = {}
        for it in items_all:
            if it.item_number not in grouped:
                grouped[it.item_number] = {
                    "id": it.id,
                    "item_number": it.item_number,
                    "item_name": it.item_name,
                    "first_fail_bin": None,
                    "unit": it.unit,
                    "lower_limit": it.lower_limit,
                    "upper_limit": it.upper_limit,
                    "exec_qty": 0,
                    "fail_count": 0,
                    "fail_rate": 0.0,
                    "yield_rate": 1.0,
                    "mean": None,
                    "stdev": None,
                    "min_val": None,
                    "max_val": None,
                    "cpu": None,
                    "cpl": None,
                    "cpk": None,
                    "comment": saved_comments.get(it.item_name, "") if isinstance(saved_comments, dict) else "",
                }
            if it.site == 0:
                grouped[it.item_number].update({
                    "id": it.id,
                    "unit": it.unit,
                    "lower_limit": it.lower_limit,
                    "upper_limit": it.upper_limit,
                    "exec_qty": it.exec_qty or 0,
                    "fail_count": it.fail_count or 0,
                    "fail_rate": it.fail_rate or 0.0,
                    "yield_rate": it.yield_rate if it.yield_rate is not None else 1.0,
                    "mean": it.mean,
                    "stdev": it.stdev,
                    "min_val": it.min_val,
                    "max_val": it.max_val,
                    "cpu": it.cpu,
                    "cpl": it.cpl,
                    "cpk": it.cpk,
                    "comment": saved_comments.get(it.item_name, "") if isinstance(saved_comments, dict) else "",
                })
            else:
                grouped[it.item_number][f"mean_s{it.site}"] = it.mean
        return list(grouped.values())
    
    # Coordinates de-duplication if coordinate columns exist
    if lot.data_type == 'CP' and 'X_COORD' in df.columns and 'Y_COORD' in df.columns:
        if data_range == 'final':
            df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')
        elif data_range == 'original':
            df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='first')

    # Filter by PASS if requested
    if filter_type == 'pass' and 'SOFT_BIN' in df.columns:
        df = df[pd.to_numeric(df['SOFT_BIN'], errors='coerce').fillna(-1).astype(int).isin([1, 2])].copy()

    # Read items and limits from site=0 TestItem records
    items = db.query(TestItem).filter(
        and_(TestItem.lot_id == lot_id, TestItem.site == 0)
    ).order_by(TestItem.item_number).all()

    from app.services.stats import apply_filter, calc_param_stats

    # Group df by site
    sites = []
    df_by_site = {}
    if 'SITE_NUM' in df.columns:
        sites = sorted([int(s) for s in df['SITE_NUM'].unique() if pd.notna(s)])
        for s in sites:
            df_by_site[s] = df[df['SITE_NUM'] == s]

    result = []
    for item in items:
        if item.item_name not in df.columns:
            continue
            
        values = df[item.item_name].values.astype(float)
        exec_qty = int(df[item.item_name].notna().sum())
        
        # Apply filtering
        ll, ul = item.lower_limit, item.upper_limit
        if filter_type == 'filter_by_sigma' and len(values[~np.isnan(values)]) > 1:
            clean_vals = values[~np.isnan(values)]
            m = np.mean(clean_vals)
            s = np.std(clean_vals, ddof=1)
            ll = float(m - sigma * s)
            ul = float(m + sigma * s)

        filtered_values = apply_filter(values, filter_type, item.lower_limit, item.upper_limit, sigma)
        
        # Calculate statistics
        stats = calc_param_stats(filtered_values, ll, ul, exec_qty)
        
        # Calculate mean for each site
        site_means = {}
        for s in sites:
            s_df = df_by_site[s]
            if item.item_name in s_df.columns:
                s_vals = s_df[item.item_name].values.astype(float)
                s_filtered = apply_filter(s_vals, filter_type, item.lower_limit, item.upper_limit, sigma)
                if len(s_filtered) > 0:
                    site_means[f"mean_s{s}"] = float(np.mean(s_filtered))
                else:
                    site_means[f"mean_s{s}"] = None
            else:
                site_means[f"mean_s{s}"] = None

        # Find first fail bin
        first_fail_bin = None
        if stats.get('fail_count', 0) > 0 and 'SOFT_BIN' in df.columns:
            item_vals = df[item.item_name]
            fail_mask = (item_vals.notna()) & (
                ((item_vals < ll) if ll is not None else False) | 
                ((item_vals > ul) if ul is not None else False)
            )
            if fail_mask.any():
                first_idx = fail_mask.idxmax()
                first_fail_bin = int(df.loc[first_idx, 'SOFT_BIN'])

        result.append({
            "id": item.id,
            "item_number": item.item_number,
            "item_name": item.item_name,
            "first_fail_bin": first_fail_bin,
            "unit": item.unit,
            "lower_limit": ll,
            "upper_limit": ul,
            "comment": saved_comments.get(item.item_name, "") if isinstance(saved_comments, dict) else "",
            **stats,
            **site_means
        })

    return result


def _same_limit_value(a, b):
    """Return True when two limit values are equivalent for skip decisions."""
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return False


@router.post("/lot/{lot_id}/recalc_all_limits")
def recalc_all_limits(
    lot_id: int,
    req_data: List[dict] = Body(...),
    filter_type: str = Query("all"),
    sigma: float = Query(3.0),
    data_range: str = Query("final"),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Recalculate yield rate and fail counts for all items under new limits, and compute overall lot yield (based on Bin 1)."""
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot or not lot.parquet_path:
        raise HTTPException(status_code=404, detail="Data not found")

    df = pd.read_parquet(lot.parquet_path)
    
    # Coordinate de-duplication
    if lot.data_type == 'CP' and 'X_COORD' in df.columns and 'Y_COORD' in df.columns:
        if data_range == 'final':
            df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')
        elif data_range == 'original':
            df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='first')

    # Get original limits for all items to compute overall yield
    db_items = db.query(TestItem).filter(
        and_(TestItem.lot_id == lot_id, TestItem.site == 0)
    ).all()
    
    orig_limits = {}
    for it in db_items:
        orig_limits[it.item_name] = (it.lower_limit, it.upper_limit)

    # Map request data for quick lookup
    custom_limits = {}
    for item in req_data:
        name = item.get("item_name")
        ll = item.get("ll_new")
        ul = item.get("ul_new")
        custom_limits[name] = (ll, ul)

    # Identify invalid original limits columns (where original passing dies fail the DB limits)
    PASS_BINS = [1, 2]
    if 'SOFT_BIN' in df.columns:
        df_pass = df[pd.to_numeric(df['SOFT_BIN'], errors='coerce').fillna(-1).astype(int).isin(PASS_BINS)]
    else:
        df_pass = df

    invalid_cols = set()
    for col in df.columns:
        if col not in orig_limits:
            continue
        vals_pass = pd.to_numeric(df_pass[col], errors='coerce').values
        ll, ul = orig_limits[col]
        
        fail_pass_mask = np.zeros(len(df_pass), dtype=bool)
        if ll is not None:
            fail_pass_mask |= (vals_pass < ll)
        if ul is not None:
            fail_pass_mask |= (vals_pass > ul)
            
        if np.sum(fail_pass_mask) > 0:
            invalid_cols.add(col)

    # Calculate overall pass/fail mask for each die in the entire lot
    overall_pass = np.ones(len(df), dtype=bool)

    # We will also compute individual item fail count and yield rate
    recalc_items = []
    
    from app.services.stats import apply_filter

    for col in df.columns:
        if col not in orig_limits:
            continue
            
        vals = pd.to_numeric(df[col], errors='coerce').values
        orig_ll, orig_ul = orig_limits[col]
        
        # Apply custom limits if provided, falling back to original limits if None
        if col in custom_limits:
            ll_custom, ul_custom = custom_limits[col]
            ll_new = ll_custom if ll_custom is not None else orig_ll
            ul_new = ul_custom if ul_custom is not None else orig_ul
        else:
            ll_new, ul_new = orig_ll, orig_ul

        # A custom entry equal to the original limits counts as untouched, so an
        # invalid original-limit column is still skipped (TrimCode / zero-stdev
        # rows copy the original limits into ll_new / ul_new).
        limits_unchanged = _same_limit_value(ll_new, orig_ll) and _same_limit_value(ul_new, orig_ul)
        if limits_unchanged and col in invalid_cols:
            continue
            
        # Check how it affects ALL dies in the lot (Absolute Yield)
        col_pass = np.ones(len(df), dtype=bool)
        if ll_new is not None:
            col_pass &= ~(vals < ll_new)
        if ul_new is not None:
            col_pass &= ~(vals > ul_new)
        # Combine to overall pass mask for all dies
        overall_pass &= col_pass

        # Compute individual stats for custom-limited items
        if col in custom_limits:
            clean = vals[~np.isnan(vals)]
            total_valid = len(clean)
            
            # Apply filter
            filtered_values = apply_filter(vals, filter_type, ll_new, ul_new, sigma)
            clean_filtered = filtered_values[~np.isnan(filtered_values)]
            
            fail_count = 0
            if ll_new is not None:
                fail_count += int(np.sum(clean_filtered < ll_new))
            if ul_new is not None:
                fail_count += int(np.sum(clean_filtered > ul_new))
                
            yield_rate = (total_valid - fail_count) / total_valid if total_valid > 0 else 1.0
            
            recalc_items.append({
                "item_name": col,
                "fail_new": fail_count,
                "yield_new": round(yield_rate, 6)
            })

    # Compute overall lot yield rate based on the entire wafer de-duplicated total dies
    total_dies = len(df)
    new_pass_count = int(np.sum(overall_pass))
    overall_yield_rate = float(new_pass_count / total_dies) if total_dies > 0 else 1.0

    return {
        "overall_yield_new": round(overall_yield_rate, 6),
        "items": recalc_items
    }


@router.post("/multi_lot/recalc_all_limits")
def recalc_multi_lot_limits(
    lot_ids: str = Query(...),
    req_data: List[dict] = Body(...),
    filter_type: str = Query("all"),
    sigma: float = Query(3.0),
    data_range: str = Query("final"),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Recalculate yield rate and fail counts for multi-lot items under new limits, and compute overall combined yield (based on Bin 1)."""
    id_list = [int(x) for x in lot_ids.split(",") if x.strip()]
    if not id_list:
        raise HTTPException(status_code=400, detail="Invalid lot IDs")

    lots = db.query(Lot).filter(Lot.id.in_(id_list)).all()
    if not lots:
        raise HTTPException(status_code=404, detail="Lots not found")

    # Map request data for quick lookup
    custom_limits = {}
    for item in req_data:
        name = item.get("item_name")
        ll = item.get("ll_new")
        ul = item.get("ul_new")
        custom_limits[name] = (ll, ul)

    total_dies_all_lots = 0
    total_new_bin1_dies_all_lots = 0
    
    # Accumulate stats per item across all lots
    item_stats = {name: {"total_valid": 0, "fail_count": 0} for name in custom_limits}
    
    from app.services.stats import apply_filter

    for lot in lots:
        if not lot.parquet_path:
            continue
            
        df = pd.read_parquet(lot.parquet_path)
        
        # Coordinate de-duplication
        if lot.data_type == 'CP' and 'X_COORD' in df.columns and 'Y_COORD' in df.columns:
            if data_range == 'final':
                df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')
            elif data_range == 'original':
                df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='first')

        # Get original limits for all items to compute overall yield
        db_items = db.query(TestItem).filter(
            and_(TestItem.lot_id == lot.id, TestItem.site == 0)
        ).all()
        
        orig_limits = {}
        for it in db_items:
            orig_limits[it.item_name] = (it.lower_limit, it.upper_limit)

    total_dies_all_lots = 0
    total_new_pass_dies_all_lots = 0
    
    # Accumulate stats per item across all lots
    item_stats = {name: {"total_valid": 0, "fail_count": 0} for name in custom_limits}
    
    from app.services.stats import apply_filter

    for lot in lots:
        if not lot.parquet_path:
            continue
            
        df = pd.read_parquet(lot.parquet_path)
        
        # Coordinate de-duplication
        if lot.data_type == 'CP' and 'X_COORD' in df.columns and 'Y_COORD' in df.columns:
            if data_range == 'final':
                df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')
            elif data_range == 'original':
                df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='first')

        # Get original limits for all items to compute overall yield
        db_items = db.query(TestItem).filter(
            and_(TestItem.lot_id == lot.id, TestItem.site == 0)
        ).all()
        
        orig_limits = {}
        for it in db_items:
            orig_limits[it.item_name] = (it.lower_limit, it.upper_limit)

        # Identify invalid original limits columns (where original passing dies fail the DB limits) for this lot
        PASS_BINS = [1, 2]
        if 'SOFT_BIN' in df.columns:
            df_pass = df[pd.to_numeric(df['SOFT_BIN'], errors='coerce').fillna(-1).astype(int).isin(PASS_BINS)]
        else:
            df_pass = df

        invalid_cols = set()
        for col in df.columns:
            if col not in orig_limits:
                continue
            vals_pass = pd.to_numeric(df_pass[col], errors='coerce').values
            ll, ul = orig_limits[col]
            
            fail_pass_mask = np.zeros(len(df_pass), dtype=bool)
            if ll is not None:
                fail_pass_mask |= (vals_pass < ll)
            if ul is not None:
                fail_pass_mask |= (vals_pass > ul)
                
            if np.sum(fail_pass_mask) > 0:
                invalid_cols.add(col)

        # Calculate overall pass/fail mask for each die in the entire lot
        overall_pass = np.ones(len(df), dtype=bool)

        for col in df.columns:
            if col not in orig_limits:
                continue
                
            vals = pd.to_numeric(df[col], errors='coerce').values
            orig_ll, orig_ul = orig_limits[col]
            
            # Apply custom limits if provided, falling back to original limits if None
            if col in custom_limits:
                ll_custom, ul_custom = custom_limits[col]
                ll_new = ll_custom if ll_custom is not None else orig_ll
                ul_new = ul_custom if ul_custom is not None else orig_ul
            else:
                ll_new, ul_new = orig_ll, orig_ul

            # A custom entry equal to the original limits counts as untouched, so an
            # invalid original-limit column is still skipped (TrimCode / zero-stdev
            # rows copy the original limits into ll_new / ul_new).
            limits_unchanged = _same_limit_value(ll_new, orig_ll) and _same_limit_value(ul_new, orig_ul)
            if limits_unchanged and col in invalid_cols:
                continue
                
            # Check how it affects ALL dies in the lot
            col_pass = np.ones(len(df), dtype=bool)
            if ll_new is not None:
                col_pass &= ~(vals < ll_new)
            if ul_new is not None:
                col_pass &= ~(vals > ul_new)
            # Combine to overall pass mask for all dies
            overall_pass &= col_pass

            # Compute individual stats for custom-limited items
            if col in custom_limits:
                clean = vals[~np.isnan(vals)]
                
                # Apply filter
                filtered_values = apply_filter(vals, filter_type, ll_new, ul_new, sigma)
                clean_filtered = filtered_values[~np.isnan(filtered_values)]
                
                fail_count = 0
                if ll_new is not None:
                    fail_count += int(np.sum(clean_filtered < ll_new))
                if ul_new is not None:
                    fail_count += int(np.sum(clean_filtered > ul_new))
                    
                item_stats[col]["total_valid"] += len(clean)
                item_stats[col]["fail_count"] += fail_count

        total_dies_all_lots += len(df)
        total_new_pass_dies_all_lots += int(np.sum(overall_pass))

    # Format individual item results
    recalc_items = []
    for col, stats in item_stats.items():
        tv = stats["total_valid"]
        fc = stats["fail_count"]
        yr = (tv - fc) / tv if tv > 0 else 1.0
        recalc_items.append({
            "item_name": col,
            "fail_new": fc,
            "yield_new": round(yr, 6)
        })

    overall_yield_rate = float(total_new_pass_dies_all_lots / total_dies_all_lots) if total_dies_all_lots > 0 else 1.0

    return {
        "overall_yield_new": round(overall_yield_rate, 6),
        "items": recalc_items
    }


import json

CUSTOM_LIMITS_DIR = os.path.join(os.path.dirname(UPLOAD_DIR), "custom_limits")
os.makedirs(CUSTOM_LIMITS_DIR, exist_ok=True)

@router.post("/lot/{lot_id}/save_custom_limits")
def save_custom_limits(
    lot_id: int,
    req_data: List[dict] = Body(...),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Save custom limits for a lot persistently to disk."""
    filepath = os.path.join(CUSTOM_LIMITS_DIR, f"lot_{lot_id}.json")
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(req_data, f, ensure_ascii=False, indent=2)
    return {"status": "success"}

@router.get("/lot/{lot_id}/custom_limits")
def get_custom_limits(
    lot_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Retrieve saved custom limits for a lot."""
    filepath = os.path.join(CUSTOM_LIMITS_DIR, f"lot_{lot_id}.json")
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

@router.post("/multi_lot/save_custom_limits")
def save_multi_lot_custom_limits(
    lot_ids: str = Query(...),
    req_data: List[dict] = Body(...),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Save custom limits for multiple lots persistently to disk."""
    sorted_ids = "_".join(sorted(x.strip() for x in lot_ids.split(",") if x.strip()))
    filepath = os.path.join(CUSTOM_LIMITS_DIR, f"multilot_{sorted_ids}.json")
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(req_data, f, ensure_ascii=False, indent=2)
    return {"status": "success"}

@router.get("/multi_lot/custom_limits")
def get_multi_lot_custom_limits(
    lot_ids: str = Query(...),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Retrieve saved custom limits for multiple lots."""
    sorted_ids = "_".join(sorted(x.strip() for x in lot_ids.split(",") if x.strip()))
    filepath = os.path.join(CUSTOM_LIMITS_DIR, f"multilot_{sorted_ids}.json")
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []


@router.post("/lot/{lot_id}/item_comments")
def save_lot_item_comments(
    lot_id: int,
    req_data: dict = Body(...),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Save parameter item comments for a single lot persistently to disk."""
    filepath = os.path.join(ITEM_COMMENTS_DIR, f"lot_{lot_id}.json")
    # If a list was passed, convert to dict
    comments_map = {}
    if isinstance(req_data, list):
        for item in req_data:
            if isinstance(item, dict) and "item_name" in item:
                comments_map[item["item_name"]] = item.get("comment", "")
    elif isinstance(req_data, dict):
        comments_map = req_data

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(comments_map, f, ensure_ascii=False, indent=2)
    return {"status": "success"}


@router.get("/lot/{lot_id}/item_comments")
def get_lot_item_comments(
    lot_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Retrieve saved parameter item comments for a single lot."""
    filepath = os.path.join(ITEM_COMMENTS_DIR, f"lot_{lot_id}.json")
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


@router.post("/multi_lot/item_comments")
def save_multi_lot_item_comments(
    lot_ids: str = Query(...),
    req_data: dict = Body(...),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Save parameter item comments for multiple lots persistently to disk."""
    sorted_ids = "_".join(sorted(x.strip() for x in lot_ids.split(",") if x.strip()))
    filepath = os.path.join(ITEM_COMMENTS_DIR, f"multilot_{sorted_ids}.json")
    comments_map = {}
    if isinstance(req_data, list):
        for item in req_data:
            if isinstance(item, dict) and "item_name" in item:
                comments_map[item["item_name"]] = item.get("comment", "")
    elif isinstance(req_data, dict):
        comments_map = req_data

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(comments_map, f, ensure_ascii=False, indent=2)
    return {"status": "success"}


@router.get("/multi_lot/item_comments")
def get_multi_lot_item_comments(
    lot_ids: str = Query(...),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Retrieve saved parameter item comments for multiple lots."""
    sorted_ids = "_".join(sorted(x.strip() for x in lot_ids.split(",") if x.strip()))
    filepath = os.path.join(ITEM_COMMENTS_DIR, f"multilot_{sorted_ids}.json")
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


@router.post("/lot/{lot_id}/export_items/start")
def start_export_test_items(
    lot_id: int,
    background_tasks: BackgroundTasks,
    filter_type: str = Query("all"),
    sigma: float = Query(3.0),
    data_range: str = Query("final"),
    chars_row: int = Query(3),
    delta_site: float = Query(3.0),
    selected_items: str = Query(""),
    site_mode: str = Query("site"),
    export_mode: str = Query("hist"),
    scatter_y_mode: str = Query("auto"),
    scatter_sigma_n: float = Query(6.0),
    db: Session = Depends(get_db),
):
    """Start asynchronous export task"""
    task_id = str(uuid.uuid4())
    export_tasks[task_id] = {
        "status": "processing",
        "progress": 0,
        "result_path": None,
        "filename": f"LOT_{lot_id}_FullReport_{filter_type}.xlsx",
        "created_at": time.time()
    }
    
    background_tasks.add_task(
        run_export_task,
        task_id, lot_id, filter_type, sigma, data_range, chars_row, delta_site, selected_items, site_mode,
        export_mode, scatter_y_mode, scatter_sigma_n, db
    )
    
    return {"task_id": task_id}

@router.get("/export_items/status/{task_id}")
def get_export_status(task_id: str):
    """查询导出任务进度"""
    if task_id not in export_tasks:
        raise HTTPException(status_code=404, detail="任务不存在")
    
    task = export_tasks[task_id]
    return {
        "status": task["status"],
        "progress": task["progress"],
        "error": task.get("error"),
        "filename": task.get("filename"),
        "ready": bool(task.get("result_path") or task.get("result")),
    }

@router.get("/export_items/download/{task_id}")
def download_export_result(
    task_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """下载导出结果（兼容磁盘文件和内存BytesIO两种存储方式）"""
    if task_id not in export_tasks:
        raise HTTPException(status_code=404, detail="任务不存在")
    
    task = export_tasks[task_id]
    if task["status"] != "completed":
        raise HTTPException(status_code=400, detail="任务尚未完成")

    filename = task.get("filename", "Report.xlsx")
    encoded_filename = quote(filename)

    record_user_log(
        db=db,
        action="DOWNLOAD",
        target_type="REPORT",
        target_name=filename,
        user=current_user,
        request=request,
        detail=f"Downloaded test items analysis report ({filename})",
    )

    # 方式1：磁盘文件（单LOT任务）— 可能是 zip 或 xlsx
    result_path = task.get("result_path")
    if result_path:
        if not os.path.exists(result_path):
            raise HTTPException(status_code=404, detail="导出文件不存在")
        _is_zip = filename.lower().endswith(".zip")
        _media = "application/zip" if _is_zip else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        return FileResponse(
            result_path,
            media_type=_media,
            filename=filename,
        )

    # 方式2：内存BytesIO（多LOT任务）
    result_bytes = task.get("result")
    if result_bytes is not None:
        result_bytes.seek(0)
        content = result_bytes.read()
        return StreamingResponse(
            io.BytesIO(content),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_filename}",
                "Content-Length": str(len(content)),
            }
        )

    raise HTTPException(status_code=404, detail="导出文件不存在")

def run_export_task(
    task_id: str,
    lot_id: int,
    filter_type: str,
    sigma: float,
    data_range: str,
    chars_row: int,
    delta_site: float,
    selected_items: str,
    site_mode: str,
    export_mode: str,
    scatter_y_mode: str,
    scatter_sigma_n: float,
    db: Session
):
    """后台执行导出任务"""
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        import xlsxwriter
        import pandas as pd
        import io
        import numpy as np
        import zipfile
        import re as _re

        export_tasks[task_id]["progress"] = 5
        
        lot = db.query(Lot).filter(Lot.id == lot_id).first()
        if not lot:
            export_tasks[task_id].update({"status": "failed", "error": "LOT不存在"})
            return

        # 规范导出文件名: {filename去后缀}_hist{MMDDHHMMSS}.zip
        # 最上方名称 = lot.filename, 去掉常见压缩/数据后缀(.csv.zip/.xlsx/.csv/.zip等)
        _base_name = lot.filename or f"LOT_{lot_id}"
        _base_name = _re.sub(r'\.(?:csv\.zip|xlsx|xls|csv|zip|txt|std|dat)(?:\.gz)?$', '', _base_name, flags=_re.IGNORECASE)
        _hist_suffix = time.strftime("%m%d%H%M%S", time.localtime())
        _zip_filename = f"{_base_name}_hist{_hist_suffix}.zip"
        _xlsx_inside = f"{_base_name}_hist{_hist_suffix}.xlsx"

        # 1. 获取数据
        lot_info = get_lot_info(lot_id, db)
        items_summary = get_test_items_summary(lot_id, filter_type, sigma, data_range, db)
        
        if selected_items:
            try:
                sel_nums = [int(x.strip()) for x in selected_items.split(',') if x.strip()]
                if sel_nums:
                    items_summary = [it for it in items_summary if it['item_number'] in sel_nums]
            except ValueError:
                pass

        bin_data = get_bin_summary(lot_id, data_range, "all", db)
        map_result = get_wafer_bin_map(lot_id, data_range, "all", db)

        export_tasks[task_id]["progress"] = 10

        # 预读数据
        df_all = pd.read_parquet(lot.parquet_path)
        if lot_info.get('data_type') == 'CP' and 'X_COORD' in df_all.columns and 'Y_COORD' in df_all.columns:
            if data_range == 'final':
                df_all = df_all.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')
            elif data_range == 'original':
                df_all = df_all.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='first')

        output_path = os.path.join(EXPORT_RESULT_DIR, f"{task_id}.xlsx")
        final_zip_path = os.path.join(EXPORT_RESULT_DIR, f"{task_id}.zip")
        with pd.ExcelWriter(output_path, engine='xlsxwriter') as writer:
            workbook = writer.book
            
            # ─── Sheet 1: Stats & Info ───
            stats_sheet = workbook.add_worksheet('Stats')
            
            # 定义格式
            info_label_fmt = workbook.add_format({'bold': True, 'border': 1, 'bg_color': '#F2F2F2', 'align': 'left'})
            info_val_fmt = workbook.add_format({'border': 1, 'align': 'left'})
            
            info_labels = {
                "filename": "名称", "program": "程序", "test_machine": "测试机",
                "station_count": "工位数", "die_count": "测试数量",
                "yield_rate": "良率", "data_type": "测试阶段", "test_date": "测试日期"
            }
            row = 0
            for key, label in info_labels.items():
                val = lot_info.get(key)
                if key == 'yield_rate' and val is not None:
                    val = f"{val*100:.2f}%"
                elif key == 'test_date' and val:
                    try:
                        from datetime import datetime
                        if isinstance(val, str):
                            val = datetime.fromisoformat(val).strftime('%Y-%m-%d %H:%M:%S')
                    except: pass
                stats_sheet.write(row, 0, label, info_label_fmt)
                stats_sheet.write(row, 1, str(val) if val is not None else "", info_val_fmt)
                row += 1
            
            row += 2 # 空两行
            df_stats = pd.DataFrame(items_summary)
            if not df_stats.empty:
                # 1. 计算 Mean Delta 和 Mean_%
                site_cols = [c for c in df_stats.columns if c.startswith('mean_s')]
                if site_cols:
                    df_sites = df_stats[site_cols].apply(pd.to_numeric, errors='coerce')
                    df_stats['mean_delta'] = df_sites.max(axis=1) - df_sites.min(axis=1)
                    df_stats['mean_pct'] = df_stats['mean_delta'] / df_stats['mean'].replace(0, np.nan)
                
                # 2. 构建 Mapping
                column_mapping = {
                    'item_number': '#', 'first_fail_bin': 'Bin', 'item_name': 'TestItem', 'lower_limit': 'L.Limit',
                    'upper_limit': 'U.Limit', 'unit': 'Units', 'min_val': 'Min',
                    'max_val': 'Max', 'exec_qty': 'Exec Qty', 'fail_count': 'Failures',
                    'fail_rate': 'Fail Rate', 'yield_rate': 'Yield', 'mean': 'Mean',
                    'stdev': 'Stdev', 'cpu': 'CPU', 'cpl': 'CPL', 'cpk': 'CPK'
                }
                
                # 动态添加 Site Means
                sorted_site_cols = sorted(site_cols, key=lambda x: int(x.replace('mean_s', '')))
                for sc in sorted_site_cols:
                    site_num = sc.replace('mean_s', '')
                    column_mapping[sc] = f'Mean_S{site_num}'
                
                if 'mean_delta' in df_stats.columns:
                    column_mapping['mean_delta'] = 'Mean Delta'
                    column_mapping['mean_pct'] = 'Mean_%'

                if 'comment' in df_stats.columns:
                    column_mapping['comment'] = 'Comment'

                existing_cols = [c for c in column_mapping.keys() if c in df_stats.columns]
                df_stats = df_stats[existing_cols].rename(columns=column_mapping)
                if 'Fail Rate' in df_stats.columns:
                    df_stats['Fail Rate'] = df_stats['Fail Rate'].apply(lambda x: float(x) if pd.notna(x) else 0.0)
                if 'Yield' in df_stats.columns:
                    df_stats['Yield'] = df_stats['Yield'].apply(lambda x: float(x) if pd.notna(x) else None)

                
                # 写入参数统计表并应用格式
                start_stats_row = row
                num_rows = len(df_stats)
                num_cols = len(df_stats.columns)
                
                for r_idx in range(num_rows + 1): # +1 为表头
                    for c_idx in range(num_cols):
                        is_header = (r_idx == 0)
                        col_name = df_stats.columns[c_idx]
                        is_test_item = (col_name == 'TestItem')
                        is_comment = (col_name == 'Comment')
                        
                        fmt_props = {'border': 1, 'valign': 'vcenter'}
                        
                        # 粗外侧框线
                        if r_idx == 0: fmt_props['top'] = 2
                        if r_idx == num_rows: fmt_props['bottom'] = 2
                        if c_idx == 0: fmt_props['left'] = 2
                        if c_idx == num_cols - 1: fmt_props['right'] = 2
                        
                        if is_header:
                            fmt_props.update({'bold': True, 'align': 'center', 'bg_color': '#D9D9D9'})
                            val = col_name
                        else:
                            fmt_props['align'] = 'left' if (is_test_item or is_comment) else 'center'
                            val = df_stats.iloc[r_idx - 1, c_idx]
                            if pd.isna(val): val = ""
                            if isinstance(val, (int, float)):
                                if col_name in ['Fail Rate', 'Yield', 'Mean_%']:
                                    fmt_props['num_format'] = '0.00%'
                                elif col_name not in ['#', 'Bin', 'Exec Qty', 'Failures', 'TestItem', 'Units', 'Comment']:
                                    # 其余数据保留原样，但超过4位时保留4位 (Excel 0.#### 格式)
                                    fmt_props['num_format'] = '0.####'
                            
                            # CPK/CPU/CPL 染色逻辑
                            if col_name in ['CPU', 'CPL', 'CPK'] and isinstance(val, (int, float)):
                                if val < 1.0:
                                    fmt_props.update({'font_color': 'red', 'bold': True})
                                elif val < 1.33:
                                    fmt_props.update({'font_color': '#FF8C00'}) # Orange
                            
                            # Mean Delta 染色逻辑
                            if col_name == 'Mean Delta' and isinstance(val, (int, float)):
                                current_mean = df_stats.iloc[r_idx - 1]['Mean']
                                threshold = abs(current_mean * (delta_site / 100))
                                if val > threshold:
                                    fmt_props.update({'font_color': 'red', 'bold': True})

                        
                        cell_fmt = workbook.add_format(fmt_props)
                        stats_sheet.write(start_stats_row + r_idx, c_idx, val, cell_fmt)

                
                # 设置列宽
                for c_idx in range(num_cols):
                    col_name = df_stats.columns[c_idx]
                    if col_name == '#': stats_sheet.set_column(c_idx, c_idx, 8)
                    elif col_name == 'Bin': stats_sheet.set_column(c_idx, c_idx, 8)
                    elif col_name == 'TestItem': stats_sheet.set_column(c_idx, c_idx, 40)
                    elif col_name == 'Comment': stats_sheet.set_column(c_idx, c_idx, 25)
                    else: stats_sheet.set_column(c_idx, c_idx, 12)


            export_tasks[task_id]["progress"] = 15

            # ─── Sheet 2: Histograms ───
            hist_sheet = workbook.add_worksheet('Histograms')
            hist_sheet.set_column(0, 0, 10)
            hist_sheet.set_column(1, 1, 30)
            hist_sheet.set_column(2, 50, 10)
            
            header_format = workbook.add_format({'bold': True, 'font_color': 'blue'})
            hist_sheet.write(0, 2, "Data:", header_format)
            hist_sheet.write(0, 3, lot.filename, header_format)
            hist_sheet.write(1, 2, "LOT:", header_format)
            hist_sheet.write(1, 3, f"{lot.lot_id}_{lot.wafer_id}" if lot.lot_id else (lot.wafer_id or ""), header_format)
            
            from app.services.stats import apply_filter, calc_param_stats, calc_hist_edges, calc_hist_x_range
            
            def draw_stats_line(ax_obj, y_pos, items_groups):
                # items_groups 为 list of list, 每一项绘制一行
                for idx, group in enumerate(items_groups):
                    line_text = "   ".join([f"{k}{v}" for k, v in group])
                    # y 轴位置向下偏移
                    current_y = y_pos - (idx * 0.05)
                    ax_obj.text(0.5, current_y, line_text, transform=ax_obj.transAxes, 
                                color='#000000', fontweight='bold', fontsize=8, ha='center')

            # ─── Parallel chart rendering (persistent process pool) ───
            # Worker module is pure (no app imports) so spawn stays fast.
            import multiprocessing as _mp
            from concurrent.futures import ProcessPoolExecutor as _PPE
            from app.workers.hist_worker import _hist_worker_init, _render_chart_export

            # Persistent global pool (created once, reused across exports)
            global _HIST_POOL
            if '_HIST_POOL' not in globals() or globals().get('_HIST_POOL') is None:
                _ctx_pool = _mp.get_context('spawn')
                _HIST_POOL = _PPE(max_workers=min(4, _mp.cpu_count()), mp_context=_ctx_pool)

            _n_workers = min(4, _mp.cpu_count())
            lot_label = f"{lot.lot_id}_{lot.wafer_id}" if lot.lot_id else (lot.wafer_id or "ALL")

            # Column-selective parquet read: only needed columns
            import pyarrow.parquet as _pq
            _pf = _pq.ParquetFile(lot.parquet_path)
            _all_cols = [f.name for f in _pf.schema]
            _param_cols = [it['item_name'] for it in items_summary if it['item_name'] in _all_cols]
            _needed_cols = list(set([c for c in (['SITE_NUM', 'X_COORD', 'Y_COORD'] + _param_cols) if c in _all_cols]))

            _items_data = [{'item_number': it['item_number'], 'item_name': it['item_name'],
                            'lower_limit': it.get('lower_limit'), 'upper_limit': it.get('upper_limit'),
                            'unit': it.get('unit')} for it in items_summary]
            _total_render = len(_items_data)

            # Setup phase: each worker reads parquet + creates reusable figure.
            # Submit init to each of the N workers (idempotent; extra calls just re-init).
            _init_futs = [_HIST_POOL.submit(_hist_worker_init, lot.parquet_path, _needed_cols,
                                            _items_data, site_mode, lot_label, filter_type, sigma,
                                            scatter_y_mode, scatter_sigma_n, export_mode)
                          for _ in range(_n_workers)]
            for _f in _init_futs:
                _f.result()

            # Render phase: ex.map is the optimized batch pattern.
            _t0 = __import__('time').time()
            _raw_results = list(_HIST_POOL.map(_render_chart_export, range(_total_render)))
            _t1 = __import__('time').time()
            print(f"[export] render phase ({export_mode}): {_total_render} items in {_t1-_t0:.1f}s ({(_t1-_t0)/max(_total_render,1)*1000:.0f}ms/item)", flush=True)
            _done = sum(1 for _r in _raw_results if _r and _r[1])
            export_tasks[task_id]["progress"] = 15 + int((_done / max(_total_render, 1)) * 65)

            # Insert phase: write images into Excel in main process (openpyxl/xlsxwriter).
            for _i, _res_tuple in enumerate(_raw_results):
                if not _res_tuple or not _res_tuple[1]:
                    continue
                _it = _items_data[_i]
                charts = _res_tuple[1]

                if export_mode == 'both':
                    _group_idx = _i
                    _r_idx = _group_idx * 22 + 2
                    _info_r_idx = _group_idx * 22 + 6
                    hist_sheet.write(_info_r_idx, 0, _it['item_number'])
                    hist_sheet.write(_info_r_idx, 1, _it['item_name'])

                    h_png = charts.get('hist')
                    if h_png:
                        hist_sheet.insert_image(_r_idx, 2, f'h_{_i}.png',
                                                {'image_data': io.BytesIO(h_png), 'x_scale': 1.0, 'y_scale': 1.0})
                    s_png = charts.get('scatter')
                    if s_png:
                        hist_sheet.insert_image(_r_idx, 9, f's_{_i}.png',
                                                {'image_data': io.BytesIO(s_png), 'x_scale': 1.0, 'y_scale': 1.0})
                elif export_mode == 'scatter':
                    s_png = charts.get('scatter')
                    if not s_png:
                        continue
                    _group_idx = _i // chars_row
                    _within = _i % chars_row
                    _r_idx = _group_idx * 22 + 2
                    _c_idx = _within * 7 + 2
                    _info_r_idx = _group_idx * 22 + 6 + _within
                    hist_sheet.write(_info_r_idx, 0, _it['item_number'])
                    hist_sheet.write(_info_r_idx, 1, _it['item_name'])
                    hist_sheet.insert_image(_r_idx, _c_idx, f's_{_i}.png',
                                            {'image_data': io.BytesIO(s_png), 'x_scale': 1.0, 'y_scale': 1.0})
                else:
                    h_png = charts.get('hist')
                    if not h_png:
                        continue
                    _group_idx = _i // chars_row
                    _within = _i % chars_row
                    _r_idx = _group_idx * 22 + 2
                    _c_idx = _within * 7 + 2
                    _info_r_idx = _group_idx * 22 + 6 + _within
                    hist_sheet.write(_info_r_idx, 0, _it['item_number'])
                    hist_sheet.write(_info_r_idx, 1, _it['item_name'])
                    hist_sheet.insert_image(_r_idx, _c_idx, f'h_{_i}.png',
                                            {'image_data': io.BytesIO(h_png), 'x_scale': 1.0, 'y_scale': 1.0})

            export_tasks[task_id]["progress"] = 80

            # ─── Sheet 3: Bin Info & Map ───
            bin_sheet = workbook.add_worksheet('BinInfo')
            
            # 表头信息格式 (Lot Info)
            info_label_fmt = workbook.add_format({'bold': True, 'border': 1, 'bg_color': '#F2F2F2', 'align': 'left'})
            info_val_fmt = workbook.add_format({'border': 1, 'align': 'left'})

            info_row = 0
            bin_sheet.write_row(info_row, 0, ['Lot Information', ''], workbook.add_format({'bold': True, 'font_size': 12}))
            info_row += 1
            for key, label in info_labels.items():
                val = lot_info.get(key)
                if key == 'yield_rate' and val is not None: val = f"{val*100:.2f}%"
                bin_sheet.write(info_row, 0, label, info_label_fmt)
                bin_sheet.write(info_row, 1, str(val) if val is not None else "", info_val_fmt)
                info_row += 1
            
            pass_bins = _get_pass_bins(lot_id, db)
            row = info_row + 1
            sites = bin_data['sites']
            headers = ['Bin', 'Name'] + [f'Site{s}' for s in sites] + ['All Site', '% of total', 'Comment']
            
            # 辅助计算汇总行
            def get_site_pass(s): return sum(b['sites'].get(f'site{s}', {}).get('count', 0) for b in bin_data['bins'] if b['bin_number'] in pass_bins)
            def get_site_fail(s): return sum(b['sites'].get(f'site{s}', {}).get('count', 0) for b in bin_data['bins'] if b['bin_number'] not in pass_bins)
            def get_site_total(s): return sum(b['sites'].get(f'site{s}', {}).get('count', 0) for b in bin_data['bins'])
            total_pass = sum(b['all_site_count'] for b in bin_data['bins'] if b['bin_number'] in pass_bins)
            total_fail = sum(b['all_site_count'] for b in bin_data['bins'] if b['bin_number'] not in pass_bins)
            total_all = sum(b['all_site_count'] for b in bin_data['bins'])

            # 准备 Bin 表格数据
            bin_table_rows = []
            for b in bin_data['bins']:
                is_pass = b['bin_number'] in pass_bins
                r_data = [b['bin_number'], b['bin_name']]
                for s in sites: r_data.append(b['sites'].get(f'site{s}', {}).get('count', 0))
                r_data.extend([b['all_site_count'], (b.get('all_site_pct') or 0.0) / 100.0, b.get('comment', '')])
                bin_table_rows.append({'data': r_data, 'is_pass': is_pass, 'is_summary': False})

            
            bin_table_rows.append({'data': ['Passes', ''] + [get_site_pass(s) for s in sites] + [total_pass, total_pass/total_all if total_all > 0 else 0.0, ''], 'is_pass': True, 'is_summary': True})
            bin_table_rows.append({'data': ['Fails', ''] + [get_site_fail(s) for s in sites] + [total_fail, total_fail/total_all if total_all > 0 else 0.0, ''], 'is_pass': False, 'is_summary': True})
            bin_table_rows.append({'data': ['Sum', ''] + [get_site_total(s) for s in sites] + [total_all, 1.0, ''], 'is_pass': False, 'is_summary': True})


            # 写入 Bin 表格并应用格式
            start_bin_row = row
            num_bin_rows = len(bin_table_rows)
            num_bin_cols = len(headers)
            
            for r_idx in range(num_bin_rows + 1):
                for c_idx in range(num_bin_cols):
                    is_header = (r_idx == 0)
                    fmt_props = {'border': 1, 'valign': 'vcenter'}
                    
                    # 粗外侧框线
                    if r_idx == 0: fmt_props['top'] = 2
                    if r_idx == num_bin_rows: fmt_props['bottom'] = 2
                    if c_idx == 0: fmt_props['left'] = 2
                    if c_idx == num_bin_cols - 1: fmt_props['right'] = 2
                    
                    if is_header:
                        fmt_props.update({'bold': True, 'align': 'center', 'bg_color': '#D9D9D9'})
                        val = headers[c_idx]
                    else:
                        row_info = bin_table_rows[r_idx - 1]
                        val = row_info['data'][c_idx]
                        if row_info['is_summary']:
                            fmt_props.update({'bold': True, 'bg_color': '#FAFAFA', 'align': 'center'})
                        else:
                            if row_info['is_pass']: fmt_props['bg_color'] = '#E6FFE6'
                            fmt_props['align'] = 'left' if c_idx == 1 else 'center'
                        
                        # 无论是数据行还是汇总行，百分比列都应用格式
                        if headers[c_idx] == '% of total' and isinstance(val, (int, float)):
                            fmt_props['num_format'] = '0.00%'

                    
                    cell_fmt = workbook.add_format(fmt_props)
                    bin_sheet.write(start_bin_row + r_idx, c_idx, val, cell_fmt)

            
            row = start_bin_row + num_bin_rows + 1
            bin_sheet.set_column(0, len(headers)-1, 12)
            bin_sheet.set_column(1, 1, 25) # Name 列宽些，靠左
            bin_sheet.set_column(len(headers)-1, len(headers)-1, 20) # Comment 列

            
            export_tasks[task_id]["progress"] = 85

            row += 2
            if map_result['has_map'] and map_result['data']:
                import math
                import matplotlib.patches as patches
                from matplotlib.collections import PatchCollection
                from matplotlib.lines import Line2D
                df_map = pd.DataFrame(map_result['data'])
                effective_pass_bins = set(pass_bins) | {1, 2}
                primary_pass_bin = 1
                df_map['bin'] = df_map['bin'].apply(lambda b: primary_pass_bin if int(b) in effective_pass_bins else int(b))
                bin_counts = df_map['bin'].value_counts()
                FAIL_COLORS = ['#ff6b6b', '#4dabf7', '#ffd43b', '#e599f7', '#74c0fc', '#ffa94d', '#da77f2', '#ff8787', '#339af0', '#fcc419', '#cc5de8', '#22b8cf', '#ff922b', '#845ef7', '#f06595', '#66d9e8']
                BIN_COLORS = {}
                for b_num in df_map['bin'].values:
                    b_num = int(b_num)
                    if b_num not in BIN_COLORS:
                        if b_num in effective_pass_bins: BIN_COLORS[b_num] = '#69db7c'
                        else:
                            fail_count = sum(1 for v in BIN_COLORS.values() if v != '#69db7c')
                            BIN_COLORS[b_num] = FAIL_COLORS[fail_count % len(FAIL_COLORS)]
                n_bins = len(BIN_COLORS)
                # 方形 Map 画布：1000x1000，die 保持正方（不拉伸），地图居中，右侧留白放图例
                _plot_lock.acquire()
                try:
                    fig, ax = plt.subplots(figsize=(10, 10))
                    fig.subplots_adjust(left=0.06, right=0.72, top=0.93, bottom=0.10)
                except Exception:
                    _plot_lock.release()
                    raise
                xs, ys, bins = df_map['x'].values, df_map['y'].values, df_map['bin'].values
                rects = [patches.Rectangle((x - 0.5, y - 0.5), 1, 1) for x, y in zip(xs, ys)]
                colors = [BIN_COLORS.get(int(b), '#000000') for b in bins]
                pc = PatchCollection(rects, facecolors=colors, edgecolors='white', linewidths=0.5)
                ax.add_collection(pc)
                if 'retest' in df_map.columns:
                    retest_df = df_map[df_map['retest'] == True]
                    crosses = []
                    for _, r in retest_df.iterrows():
                        x, y = r['x'], r['y']; arm, thick = 0.3, 0.15
                        crosses.append(patches.Rectangle((x - thick/2, y - arm), thick, arm*2))
                        crosses.append(patches.Rectangle((x - arm, y - thick/2), arm*2, thick))
                    if crosses:
                        pc_cross = PatchCollection(crosses, facecolors=(0, 0, 0, 0.2), edgecolors='none')
                        ax.add_collection(pc_cross)
                min_x, max_x = int(df_map['x'].min()), int(df_map['x'].max())
                min_y, max_y = int(df_map['y'].min()), int(df_map['y'].max())
                ax.set_xlim(min_x - 1, max_x + 1)
                ax.set_ylim(max_y + 1, min_y - 1)
                ax.set_aspect('equal')
                ax.set_title('Wafer Bin Map', fontsize=14, pad=20, fontweight='bold')
                gridW, gridH = max_x - min_x + 1, max_y - min_y + 1
                x_step, y_step = max(1, int(math.ceil(gridW / 10.0))), max(1, int(math.ceil(gridH / 10.0)))
                ax.set_xticks(range(min_x, max_x + 1, x_step)); ax.set_yticks(range(min_y, max_y + 1, y_step))
                ax.xaxis.tick_top(); ax.yaxis.tick_left(); ax.tick_params(axis='both', which='both', length=0, labelsize=9, colors='#aaaaaa')
                for spine in ax.spines.values(): spine.set_visible(False)
                sorted_bins = sorted(BIN_COLORS.keys(), key=lambda x: (-bin_counts.get(x, 0), x))
                legend_elements = [Line2D([0], [0], marker='o', color='w', label=f'Bin{b} ({bin_counts.get(b, 0)})', markerfacecolor=BIN_COLORS[b], markersize=8, markeredgecolor='none') for b in sorted_bins]
                ax.legend(handles=legend_elements, loc='center left', bbox_to_anchor=(1.02, 0.5), frameon=False, labelcolor='#333333')
                
                img_data = io.BytesIO()
                plt.savefig(img_data, format='png', dpi=100)
                plt.close(fig)
                _plot_lock.release()
                img_data.seek(0)
                bin_sheet.insert_image(row, 0, 'wafer_map.png', {'image_data': img_data, 'x_scale': 1.0, 'y_scale': 1.0})

            export_tasks[task_id]["progress"] = 95

        # 将 xlsx 打包为 zip (解压后即 Excel), 使用规范文件名
        with zipfile.ZipFile(final_zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.write(output_path, arcname=_xlsx_inside)
        # 清理临时 xlsx
        try:
            os.remove(output_path)
        except OSError:
            pass

        export_tasks[task_id].update({
            "status": "completed",
            "progress": 100,
            "result_path": final_zip_path,
            "filename": _zip_filename
        })
    except Exception as e:
        import traceback
        traceback.print_exc()
        export_tasks[task_id].update({
            "status": "failed",
            "error": str(e)
        })

@router.get("/lot/{lot_id}/export_items_old")
def export_test_items(
    lot_id: int,
    filter_type: str = Query("all"),
    sigma: float = Query(3.0),
    data_range: str = Query("final"),
    chars_row: int = Query(3),
    selected_items: str = Query(""),
    db: Session = Depends(get_db),
):
    """导出完整Excel报告：Sheet1汇总+统计，Sheet2直方图，Sheet3 Bin汇总+Map"""
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        import xlsxwriter
    except ImportError:
        raise HTTPException(status_code=500, detail="服务器缺少必要依赖 (matplotlib, xlsxwriter)，请联系管理员安装")

    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot:
        raise HTTPException(status_code=404, detail="LOT不存在")

    # 1. 获取数据
    lot_info = get_lot_info(lot_id, db)
    items_summary = get_test_items_summary(lot_id, filter_type, sigma, data_range, db)
    
    if selected_items:
        try:
            sel_nums = [int(x.strip()) for x in selected_items.split(',') if x.strip()]
            if sel_nums:
                items_summary = [it for it in items_summary if it['item_number'] in sel_nums]
        except ValueError:
            pass

    bin_data = get_bin_summary(lot_id, data_range, "all", db)
    map_result = get_wafer_bin_map(lot_id, data_range, "all", db)

    # 预读数据，避免循环内重复读取 Parquet
    df_all = pd.read_parquet(lot.parquet_path)
    if lot_info.get('data_type') == 'CP' and 'X_COORD' in df_all.columns and 'Y_COORD' in df_all.columns:
        if data_range == 'final':
            df_all = df_all.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')
        elif data_range == 'original':
            df_all = df_all.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='first')

    output = io.BytesIO()
    # 使用 xlsxwriter 引擎以支持图片插入
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        workbook = writer.book
        
        # ─── Sheet 1: Stats & Info ───
        stats_sheet = workbook.add_worksheet('Stats')
        
        # 定义格式
        info_label_fmt = workbook.add_format({'bold': True, 'border': 1, 'bg_color': '#F2F2F2', 'align': 'left'})
        info_val_fmt = workbook.add_format({'border': 1, 'align': 'left'})
        
        info_labels = {
            "filename": "名称", "program": "程序", "test_machine": "测试机",
            "station_count": "工位数", "die_count": "测试数量",
            "yield_rate": "良率", "data_type": "测试阶段", "test_date": "测试日期"
        }
        row = 0
        for key, label in info_labels.items():
            val = lot_info.get(key)
            if key == 'yield_rate' and val is not None:
                val = f"{val*100:.2f}%"
            elif key == 'test_date' and val:
                try:
                    from datetime import datetime
                    if isinstance(val, str):
                        val = datetime.fromisoformat(val).strftime('%Y-%m-%d %H:%M:%S')
                except: pass
            stats_sheet.write(row, 0, label, info_label_fmt)
            stats_sheet.write(row, 1, str(val) if val is not None else "", info_val_fmt)
            row += 1
        
        row += 2 # 空两行
        df_stats = pd.DataFrame(items_summary)
        if not df_stats.empty:
            column_mapping = {
                'item_number': '#', 'first_fail_bin': 'Bin', 'item_name': 'TestItem', 'lower_limit': 'L.Limit',
                'upper_limit': 'U.Limit', 'unit': 'Units', 'min_val': 'Min',
                'max_val': 'Max', 'exec_qty': 'Exec Qty', 'fail_count': 'Failures',
                'fail_rate': 'Fail Rate', 'yield_rate': 'Yield', 'mean': 'Mean',
                'stdev': 'Stdev', 'cpu': 'CPU', 'cpl': 'CPL', 'cpk': 'CPK'
            }
            if 'comment' in df_stats.columns:
                column_mapping['comment'] = 'Comment'
            existing_cols = [c for c in column_mapping.keys() if c in df_stats.columns]
            df_stats = df_stats[existing_cols].rename(columns=column_mapping)
            # 格式化百分比
            if 'Fail Rate' in df_stats.columns:
                df_stats['Fail Rate'] = df_stats['Fail Rate'].apply(lambda x: float(x) if pd.notna(x) else 0.0)
            if 'Yield' in df_stats.columns:
                df_stats['Yield'] = df_stats['Yield'].apply(lambda x: float(x) if pd.notna(x) else None)

            
            # 写入参数统计表并应用格式
            start_stats_row = row
            num_rows = len(df_stats)
            num_cols = len(df_stats.columns)
            
            for r_idx in range(num_rows + 1): # +1 为表头
                for c_idx in range(num_cols):
                    is_header = (r_idx == 0)
                    col_name = df_stats.columns[c_idx]
                    is_test_item = (col_name == 'TestItem')
                    is_comment = (col_name == 'Comment')
                    
                    fmt_props = {'border': 1, 'valign': 'vcenter'}
                    
                    # 粗外侧框线
                    if r_idx == 0: fmt_props['top'] = 2
                    if r_idx == num_rows: fmt_props['bottom'] = 2
                    if c_idx == 0: fmt_props['left'] = 2
                    if c_idx == num_cols - 1: fmt_props['right'] = 2
                    
                    if is_header:
                        fmt_props.update({'bold': True, 'align': 'center', 'bg_color': '#D9D9D9'})
                        val = col_name
                    else:
                        fmt_props['align'] = 'left' if (is_test_item or is_comment) else 'center'
                        val = df_stats.iloc[r_idx - 1, c_idx]
                        if pd.isna(val): val = ""
                        if col_name in ['Fail Rate', 'Yield'] and isinstance(val, (int, float)):
                            fmt_props['num_format'] = '0.00%'
                        
                        # CPK/CPU/CPL 染色逻辑
                        if col_name in ['CPU', 'CPL', 'CPK'] and isinstance(val, (int, float)):
                            if val < 1.0:
                                fmt_props.update({'font_color': 'red', 'bold': True})
                            elif val < 1.33:
                                fmt_props.update({'font_color': '#FF8C00'}) # Orange

                    
                    cell_fmt = workbook.add_format(fmt_props)
                    stats_sheet.write(start_stats_row + r_idx, c_idx, val, cell_fmt)

            
            # 设置列宽
            for c_idx in range(num_cols):
                col_name = df_stats.columns[c_idx]
                if col_name == '#': stats_sheet.set_column(c_idx, c_idx, 8)
                elif col_name == 'Bin': stats_sheet.set_column(c_idx, c_idx, 8)
                elif col_name == 'TestItem': stats_sheet.set_column(c_idx, c_idx, 40)
                elif col_name == 'Comment': stats_sheet.set_column(c_idx, c_idx, 25)
                else: stats_sheet.set_column(c_idx, c_idx, 12)


        # ─── Sheet 2: Histograms ───
        hist_sheet = workbook.add_worksheet('Histograms')
        hist_sheet.set_column(0, 0, 10) # A列: 参数编号
        hist_sheet.set_column(1, 1, 30) # B列: 参数名
        hist_sheet.set_column(2, 50, 10) # 其余列宽
        
        # 写入顶部汇总信息
        header_format = workbook.add_format({'bold': True, 'font_color': 'blue'})
        hist_sheet.write(0, 2, "Data:", header_format) # C1
        hist_sheet.write(0, 3, lot.filename, header_format) # D1
        hist_sheet.write(1, 2, "LOT:", header_format) # C2
        hist_sheet.write(1, 3, f"{lot.lot_id}_{lot.wafer_id}" if lot.lot_id else (lot.wafer_id or ""), header_format) # D2
        
        from app.services.stats import apply_filter, calc_param_stats, calc_hist_edges, calc_hist_x_range
        
        def draw_stats_line(ax_obj, y_pos, items_list):
            # 拼接统计信息为单行，用3个空格分隔
            line_text = "   ".join([f"{k}{v}" for k, v in items_list])
            ax_obj.text(0.5, y_pos, line_text, transform=ax_obj.transAxes, 
                        color='#00008B', fontweight='bold', fontsize=8, ha='center')

        # 复用 figure 以提升速度
        fig, ax = plt.subplots(figsize=(5.47, 4.5)) 
        SITE_COLORS = ['#ff6b6b', '#4dabf7', '#69db7c', '#ffd43b', '#e599f7', '#74c0fc', '#a9e34b', '#ffa94d']
        chars_row = 2 # 每行显示的图表数
        
        for i, item in enumerate(items_summary):
            p_name = item['item_name']
            p_num = item['item_number']
            
            if p_name not in df_all.columns: continue
            
            # 获取 limit 和原始数据
            ll, ul = item.get('lower_limit'), item.get('upper_limit')
            unit = item.get('unit') or ''
            
            vals = df_all[p_name].dropna().values.astype(float)
            if len(vals) == 0: continue
            
            filtered_all = apply_filter(vals, filter_type, ll, ul, sigma)
            if len(filtered_all) == 0: continue
            
            # 计算全局 Edges 和判断是否超限模式
            edges, exceeds_limit, ll_bin_idx, ul_bin_idx = calc_hist_edges(filtered_all, ll, ul)
            
            # 获取各 Site 数据
            sites_data = []
            if 'SITE_NUM' in df_all.columns:
                site_groups = df_all.dropna(subset=[p_name]).groupby('SITE_NUM')
                for site_num, site_df in site_groups:
                    if site_num == 0: continue
                    site_vals = site_df[p_name].values.astype(float)
                    site_filtered = apply_filter(site_vals, filter_type, ll, ul, sigma)
                    if len(site_filtered) > 0:
                        counts, _ = np.histogram(site_filtered, bins=edges)
                        sites_data.append({'site': int(site_num), 'counts': counts})
            
            if not sites_data:
                counts, _ = np.histogram(filtered_all, bins=edges)
                sites_data.append({'site': 0, 'counts': counts})
 
            ax.clear()
            ax.set_axisbelow(True)
            ax.yaxis.grid(True, linestyle='--', alpha=0.5, zorder=0)
            
            # 计算 Site 0 统计用于标题
            s0_stats = calc_param_stats(filtered_all, ll, ul, len(filtered_all))
            
            data_min, data_max = float(np.min(filtered_all)), float(np.max(filtered_all))
            edges_min, edges_max = float(edges[0]), float(edges[-1])
            x_range_info = calc_hist_x_range(data_min, data_max, ll, ul, edges_min, edges_max)
            x_min, x_max = x_range_info['x_min'], x_range_info['x_max']
            
            if exceeds_limit:
                # 计算一个可见的最小高度 (例如最大计数的 2%)
                max_count = np.max([np.max(s['counts']) for s in sites_data]) if sites_data else 1
                min_h = max_count * 0.02
                # 异常点锁定高度 (例如最大计数的 5%，对应前端的 5-10px)
                outlier_h = max_count * 0.05

                for idx, s in enumerate(sites_data):
                    color = SITE_COLORS[idx % len(SITE_COLORS)]
                    
                    # 计算 sigma 区间
                    sigma_l = s0_stats['mean'] - 6 * s0_stats['stdev'] if s0_stats.get('mean') is not None and s0_stats.get('stdev') is not None else None
                    sigma_u = s0_stats['mean'] + 6 * s0_stats['stdev'] if s0_stats.get('mean') is not None and s0_stats.get('stdev') is not None else None
                    
                    final_normal = []
                    final_outlier = []
                    
                    for i_bin, cnt in enumerate(s['counts']):
                        center = (edges[i_bin] + edges[i_bin+1]) / 2
                        is_outlier_type = sigma_l is not None and (center < sigma_l or center > sigma_u) and 0 < cnt < 5
                        
                        if is_outlier_type:
                            final_normal.append(0)
                            final_outlier.append(max(cnt, outlier_h))
                        elif cnt > 0:
                            # 数量在 1-5 之间时使用最小高度 min_h
                            val = max(cnt, min_h) if cnt < 5 else cnt
                            final_normal.append(val)
                            final_outlier.append(0)
                        else:
                            final_normal.append(0)
                            final_outlier.append(0)
                    
                    # 绘制正常柱子 (强制最小宽度为 X轴范围的 1.5%，避免变成一根线)
                    bar_w = 0.9
                    ax.bar(x_pos, final_normal, width=bar_w, alpha=0.7, color=color, label=f"Site{s['site']}", zorder=3)
                    # 绘制异常柱子 (如果存在)
                    if any(v > 0 for v in final_outlier):
                        ax.bar(x_pos, final_outlier, width=bar_w, alpha=0.8, color=color, zorder=4)



                
                if ll_bin_idx is not None:
                    ax.axvline(ll_bin_idx, color='red', linestyle='--', linewidth=1.5, zorder=4)
                    ax.text(ll_bin_idx, ax.get_ylim()[1]*0.5, f'LL:{ll}', color='red', fontsize=7, ha='left', va='center', rotation=90)
                if ul_bin_idx is not None:
                    ax.axvline(ul_bin_idx, color='red', linestyle='--', linewidth=1.5, zorder=4)
                    ax.text(ul_bin_idx, ax.get_ylim()[1]*0.5, f'UL:{ul}', color='red', fontsize=7, ha='right', va='center', rotation=90)
                
                # 选取 11 个 tick
                tick_indices = np.linspace(0, len(edges)-2, 11).astype(int)
                ax.set_xticks(tick_indices)
                ax.set_xticklabels([f"{edges[t]:.3f}" for t in tick_indices], rotation=30)
            else:
                bin_centers = (edges[:-1] + edges[1:]) / 2
                bin_w = edges[1] - edges[0] if len(edges) > 1 else 1
                # 计算一个可见的最小高度
                max_count = np.max([np.max(s['counts']) for s in sites_data]) if sites_data else 1
                min_h = max_count * 0.02
                outlier_h = max_count * 0.05

                for idx, s in enumerate(sites_data):
                    color = SITE_COLORS[idx % len(SITE_COLORS)]
                    
                    # 计算 sigma 区间
                    sigma_l = s0_stats['mean'] - 6 * s0_stats['stdev'] if s0_stats.get('mean') is not None and s0_stats.get('stdev') is not None else None
                    sigma_u = s0_stats['mean'] + 6 * s0_stats['stdev'] if s0_stats.get('mean') is not None and s0_stats.get('stdev') is not None else None
                    
                    final_normal = []
                    final_outlier = []
                    
                    for i_bin, cnt in enumerate(s['counts']):
                        center = (edges[i_bin] + edges[i_bin+1]) / 2
                        is_outlier_type = sigma_l is not None and (center < sigma_l or center > sigma_u) and 0 < cnt < 5
                        
                        if is_outlier_type:
                            final_normal.append(0)
                            final_outlier.append(max(cnt, outlier_h))
                        elif cnt > 0:
                            val = max(cnt, min_h) if cnt < 5 else cnt
                            final_normal.append(val)
                            final_outlier.append(0)
                        else:
                            final_normal.append(0)
                            final_outlier.append(0)

                    # 强制最小宽度为 X轴范围的 1.5%，避免变成一根线
                    bar_w = max(bin_w * 0.9, (x_max - x_min) * 0.015)
                    
                    ax.bar(bin_centers, final_normal, width=bar_w, alpha=0.7, color=color, label=f"Site{s['site']}", zorder=3)
                    if any(v > 0 for v in final_outlier):
                        ax.bar(bin_centers, final_outlier, width=bar_w, alpha=0.8, color=color, zorder=4)



                
                ax.set_xlim(x_min, x_max)
                if ll is not None:
                    ax.axvline(ll, color='red', linestyle='--', linewidth=1.5, zorder=4)
                    ax.text(ll, ax.get_ylim()[1]*0.5, f'LL:{ll}', color='red', fontsize=7, ha='left', va='center', rotation=90)
                if ul is not None:
                    ax.axvline(ul, color='red', linestyle='--', linewidth=1.5, zorder=4)
                    ax.text(ul, ax.get_ylim()[1]*0.5, f'UL:{ul}', color='red', fontsize=7, ha='right', va='center', rotation=90)
                
                ax.set_xticks(x_range_info['ticks'])
                ax.xaxis.set_major_formatter(plt.FormatStrFormatter('%.3f'))
                ax.tick_params(axis='x', rotation=30)
            
            # Sigma 线
            if filter_type == 'filter_by_sigma':
                sigma_val = float(sigma) if sigma else 3.0
                sigma_l, sigma_u = s0_stats['mean'] - sigma_val * s0_stats['stdev'], s0_stats['mean'] + sigma_val * s0_stats['stdev']
                if exceeds_limit:
                    def find_bin(val):
                        for b_i in range(len(edges)-1):
                            if edges[b_i] <= val <= edges[b_i+1]: return b_i
                        return 0 if val < edges[0] else len(edges)-2
                    ax.axvline(find_bin(sigma_l), color='#00c853', linestyle='--', linewidth=1, zorder=4)
                    ax.axvline(find_bin(sigma_u), color='#00c853', linestyle='--', linewidth=1, zorder=4)
                else:
                    ax.axvline(sigma_l, color='#00c853', linestyle='--', linewidth=1, zorder=4)
                    ax.axvline(sigma_u, color='#00c853', linestyle='--', linewidth=1, zorder=4)
            
            # 1. 标题：参数名 (黑色加粗, 字体大1号)
            ax.set_title(f"{p_num}.{p_name}", fontsize=12, fontweight='bold', color='black', pad=32)

            # 2. 参数信息：所有统计信息合并为一行 (全部使用深蓝色加粗显示)
            cpk_val = s0_stats['cpk'] if s0_stats['cpk'] is not None else 0
            stats_info = [
                ("Min=", f"{s0_stats['min_val']:.4f}"), 
                ("Max=", f"{s0_stats['max_val']:.4f}"),
                ("Mean=", f"{s0_stats['mean']:.4f}"), 
                ("Stdev=", f"{s0_stats['stdev']:.4f}"), 
                ("CPK=", f"{cpk_val:.4f}")
            ]
            draw_stats_line(ax, 1.03, stats_info)
 
            ax.set_ylabel("Parts", fontsize=8)
            # 3. X轴单位：黑色加粗, 字体大1号
            ax.set_xlabel(unit, fontsize=12, fontweight='bold', color='black')
            ax.tick_params(labelsize=7)
            
            # 添加图例在下方
            ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.22), ncol=4, fontsize=7, frameon=False)
            
            fig.tight_layout()
            img_data = io.BytesIO()
            plt.savefig(img_data, format='png', dpi=100, bbox_inches='tight')
            img_data.seek(0)
            
            # 计算位置
            group_idx = i // chars_row
            within_group_idx = i % chars_row
            r_idx = group_idx * 22 + 2
            c_idx = within_group_idx * 7 + 2
            
            # 写入参数信息在左侧 (第一列 and 第二列)，随图表分组换行
            info_r_idx = group_idx * 22 + 6 + within_group_idx
            hist_sheet.write(info_r_idx, 0, p_num)
            hist_sheet.write(info_r_idx, 1, p_name)
            
            hist_sheet.insert_image(r_idx, c_idx, 
            f'h_{i}.png', {
                'image_data': img_data,
                'x_scale': 1.0,
                'y_scale': 1.0
            })
        plt.close(fig) # 循环结束后关闭

        # ─── Sheet 3: Bin Info & Map ───
        bin_sheet = workbook.add_worksheet('BinInfo')
        
        # 定义样式 (Lot Info)
        info_label_fmt = workbook.add_format({'bold': True, 'border': 1, 'bg_color': '#F2F2F2', 'align': 'left'})
        info_val_fmt = workbook.add_format({'border': 1, 'align': 'left'})

        # 表头信息 (Lot Info)
        info_row = 0
        bin_sheet.write_row(info_row, 0, ['Lot Information', ''], workbook.add_format({'bold': True, 'font_size': 12}))
        info_row += 1
        for key, label in info_labels.items():
            val = lot_info.get(key)
            if key == 'yield_rate' and val is not None:
                val = f"{val*100:.2f}%"
            bin_sheet.write(info_row, 0, label, info_label_fmt)
            bin_sheet.write(info_row, 1, str(val) if val is not None else "", info_val_fmt)
            info_row += 1
        
        # 获取 Pass Bins
        pass_bins = _get_pass_bins(lot_id, db)
        
        # Bin 表格
        row = info_row + 1
        sites = bin_data['sites']
        headers = ['Bin', 'Name'] + [f'Site{s}' for s in sites] + ['All Site', '% of total', 'Comment']
        
        # 辅助计算函数
        def get_site_pass(s): return sum(b['sites'].get(f'site{s}', {}).get('count', 0) for b in bin_data['bins'] if b['bin_number'] in pass_bins)
        def get_site_fail(s): return sum(b['sites'].get(f'site{s}', {}).get('count', 0) for b in bin_data['bins'] if b['bin_number'] not in pass_bins)
        def get_site_total(s): return sum(b['sites'].get(f'site{s}', {}).get('count', 0) for b in bin_data['bins'])
        
        total_pass = sum(b['all_site_count'] for b in bin_data['bins'] if b['bin_number'] in pass_bins)
        total_fail = sum(b['all_site_count'] for b in bin_data['bins'] if b['bin_number'] not in pass_bins)
        total_all = sum(b['all_site_count'] for b in bin_data['bins'])

        # 准备数据
        bin_table_rows = []
        for b in bin_data['bins']:
            is_pass = b['bin_number'] in pass_bins
            r_data = [b['bin_number'], b['bin_name']]
            for s in sites: r_data.append(b['sites'].get(f'site{s}', {}).get('count', 0))
            r_data.extend([b['all_site_count'], (b.get('all_site_pct') or 0.0) / 100.0, b.get('comment', '')])
            bin_table_rows.append({'data': r_data, 'is_pass': is_pass, 'is_summary': False})

        
        bin_table_rows.append({'data': ['Passes', ''] + [get_site_pass(s) for s in sites] + [total_pass, total_pass/total_all if total_all > 0 else 0.0, ''], 'is_pass': True, 'is_summary': True})
        bin_table_rows.append({'data': ['Fails', ''] + [get_site_fail(s) for s in sites] + [total_fail, total_fail/total_all if total_all > 0 else 0.0, ''], 'is_pass': False, 'is_summary': True})
        bin_table_rows.append({'data': ['Sum', ''] + [get_site_total(s) for s in sites] + [total_all, 1.0, ''], 'is_pass': False, 'is_summary': True})


        # 写入 Bin 表格
        start_bin_row = row
        num_bin_rows = len(bin_table_rows)
        num_bin_cols = len(headers)
        
        for r_idx in range(num_bin_rows + 1):
            for c_idx in range(num_bin_cols):
                is_header = (r_idx == 0)
                fmt_props = {'border': 1, 'valign': 'vcenter'}
                
                if r_idx == 0: fmt_props['top'] = 2
                if r_idx == num_bin_rows: fmt_props['bottom'] = 2
                if c_idx == 0: fmt_props['left'] = 2
                if c_idx == num_bin_cols - 1: fmt_props['right'] = 2
                
                if is_header:
                    fmt_props.update({'bold': True, 'align': 'center', 'bg_color': '#D9D9D9'})
                    val = headers[c_idx]
                else:
                    row_info = bin_table_rows[r_idx - 1]
                    val = row_info['data'][c_idx]
                    if row_info['is_summary']:
                        fmt_props.update({'bold': True, 'bg_color': '#FAFAFA', 'align': 'center'})
                    else:
                        if row_info['is_pass']: fmt_props['bg_color'] = '#E6FFE6'
                        fmt_props['align'] = 'left' if c_idx == 1 else 'center'
                    
                    if headers[c_idx] == '% of total' and isinstance(val, (int, float)):
                        fmt_props['num_format'] = '0.00%'

                
                cell_fmt = workbook.add_format(fmt_props)
                bin_sheet.write(start_bin_row + r_idx, c_idx, val, cell_fmt)

        
        row = start_bin_row + num_bin_rows + 1
        bin_sheet.set_column(0, len(headers)-1, 12)
        bin_sheet.set_column(1, 1, 25) # Name 列宽些，靠左
        bin_sheet.set_column(len(headers)-1, len(headers)-1, 20) # Comment 列

        
        # Wafer Map
        row += 2
        if map_result['has_map'] and map_result['data']:
            import math
            import matplotlib.patches as patches
            from matplotlib.collections import PatchCollection
            from matplotlib.lines import Line2D
            
            df_map = pd.DataFrame(map_result['data'])
            
            # 隐藏逻辑: Bin 1 和 Bin 2 都认为是良品。最终合在一起显示为 Bin 1
            effective_pass_bins = set(pass_bins) | {1, 2}
            primary_pass_bin = 1
            df_map['bin'] = df_map['bin'].apply(lambda b: primary_pass_bin if int(b) in effective_pass_bins else int(b))
                
            bin_counts = df_map['bin'].value_counts()
            
            # 完全复刻前端颜色的生成逻辑：按数据顺序首次遇到则分配颜色
            FAIL_COLORS = ['#ff6b6b', '#4dabf7', '#ffd43b', '#e599f7', '#74c0fc', '#ffa94d', '#da77f2', '#ff8787', '#339af0', '#fcc419', '#cc5de8', '#22b8cf', '#ff922b', '#845ef7', '#f06595', '#66d9e8']
            BIN_COLORS = {}
            for b_num in df_map['bin'].values:
                b_num = int(b_num)
                if b_num not in BIN_COLORS:
                    if b_num in effective_pass_bins:
                        BIN_COLORS[b_num] = '#69db7c'
                    else:
                        fail_count = sum(1 for v in BIN_COLORS.values() if v != '#69db7c')
                        BIN_COLORS[b_num] = FAIL_COLORS[fail_count % len(FAIL_COLORS)]
            
            n_bins = len(BIN_COLORS)
            # 方形 Map 画布：1000x1000，die 保持正方（不拉伸），地图居中，右侧留白放图例
            fig, ax = plt.subplots(figsize=(10, 10))
            fig.subplots_adjust(left=0.06, right=0.72, top=0.93, bottom=0.10)
            
            xs = df_map['x'].values
            ys = df_map['y'].values
            bins = df_map['bin'].values
            
            # 使用 PatchCollection 绘制方块阵列（白边线达到前端Grid效果）
            rects = [patches.Rectangle((x - 0.5, y - 0.5), 1, 1) for x, y in zip(xs, ys)]
            colors = [BIN_COLORS.get(int(b), '#000000') for b in bins]
            
            pc = PatchCollection(rects, facecolors=colors, edgecolors='white', linewidths=0.5)
            ax.add_collection(pc)
            
            # 复刻前端的复测标记 (黑色半透明十字)
            if 'retest' in df_map.columns:
                retest_df = df_map[df_map['retest'] == True]
                crosses = []
                for _, r in retest_df.iterrows():
                    x, y = r['x'], r['y']
                    arm = 0.3
                    thick = 0.15
                    crosses.append(patches.Rectangle((x - thick/2, y - arm), thick, arm*2))
                    crosses.append(patches.Rectangle((x - arm, y - thick/2), arm*2, thick))
                if crosses:
                    pc_cross = PatchCollection(crosses, facecolors=(0, 0, 0, 0.2), edgecolors='none')
                    ax.add_collection(pc_cross)
            
            min_x, max_x = int(df_map['x'].min()), int(df_map['x'].max())
            min_y, max_y = int(df_map['y'].min()), int(df_map['y'].max())
            
            ax.set_xlim(min_x - 1, max_x + 1)
            ax.set_ylim(max_y + 1, min_y - 1)  # Invert Y
            ax.set_aspect('equal')
            ax.set_title('Wafer Bin Map', fontsize=14, pad=20, fontweight='bold')
            
            # 刻度标记逻辑复刻前端
            gridW = max_x - min_x + 1
            gridH = max_y - min_y + 1
            x_step = max(1, int(math.ceil(gridW / 10.0)))
            y_step = max(1, int(math.ceil(gridH / 10.0)))
            
            ax.set_xticks(range(min_x, max_x + 1, x_step))
            ax.set_yticks(range(min_y, max_y + 1, y_step))
            
            # 刻度放在上边和左侧
            ax.xaxis.tick_top()
            ax.yaxis.tick_left()
            ax.tick_params(axis='both', which='both', length=0, labelsize=9, colors='#aaaaaa')
            
            # 隐藏外边框
            for spine in ax.spines.values():
                spine.set_visible(False)
            
            # 图例排序：按前端 Fail Bins 数量降序逻辑，但把 Pass Bins 放在最前或按原顺序
            # 前端展示时，Legend顺序是 All, 然后 Fail Bins 降序。这里按 count 降序。
            sorted_bins = sorted(BIN_COLORS.keys(), key=lambda x: (-bin_counts.get(x, 0), x))
            legend_elements = [
                Line2D([0], [0], marker='o', color='w', label=f'Bin{b} ({bin_counts.get(b, 0)})',
                       markerfacecolor=BIN_COLORS[b], markersize=8, markeredgecolor='none')
                for b in sorted_bins
            ]
            ax.legend(handles=legend_elements, loc='center left', bbox_to_anchor=(1.02, 0.5), frameon=False, labelcolor='#333333')
            
            img_data = io.BytesIO()
            plt.savefig(img_data, format='png', dpi=100)
            plt.close(fig)
            img_data.seek(0)
            bin_sheet.insert_image(row, 0, 'wafer_map.png', {'image_data': img_data, 'x_scale': 1.0, 'y_scale': 1.0})

    output.seek(0)
    filename = f"LOT_{lot_id}_FullReport_{filter_type}.xlsx"
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.get("/lot/{lot_id}/info")
def get_lot_info(lot_id: int, db: Session = Depends(get_db)):
    """Retrieve lot basic information."""
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot:
        raise HTTPException(status_code=404, detail="LOT not found")
    return {
        "id": lot.id,
        "filename": lot.filename,
        "product_name": lot.product_name,
        "program": lot.program,
        "lot_id": lot.lot_id,
        "wafer_id": lot.wafer_id,
        "test_machine": lot.test_machine,
        "handler": lot.handler,
        "mp_tester": lot.mp_tester,
        "probecard": lot.probecard,
        "data_type": lot.data_type,
        "station_count": lot.station_count,
        "die_count": lot.die_count,
        "pass_count": lot.pass_count,
        "fail_count": lot.fail_count,
        "yield_rate": lot.yield_rate,
        "test_date": lot.test_date,
        "upload_date": lot.upload_date,
    }


@router.get("/lot/{lot_id}/items")
def get_test_items(
    lot_id: int,
    db: Session = Depends(get_db),
    site: int = Query(0),
):
    """Retrieve test items for a lot with integer column detection"""
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    int_cols = set()
    if lot and lot.parquet_path and os.path.exists(lot.parquet_path):
        try:
            df = pd.read_parquet(lot.parquet_path)
            for col in df.columns:
                s = df[col].dropna()
                if len(s) > 0 and pd.api.types.is_numeric_dtype(s):
                    vals = s.values
                    if np.all(np.equal(np.mod(vals, 1), 0)):
                        int_cols.add(col)
        except Exception:
            pass

    items = db.query(TestItem).filter(
        and_(TestItem.lot_id == lot_id, TestItem.site == site)
    ).order_by(TestItem.item_number).all()

    return [
        {
            "id": item.id,
            "item_number": item.item_number,
            "item_name": item.item_name,
            "unit": item.unit,
            "lower_limit": item.lower_limit,
            "upper_limit": item.upper_limit,
            "exec_qty": item.exec_qty,
            "fail_count": item.fail_count,
            "fail_rate": item.fail_rate,
            "yield_rate": item.yield_rate,
            "mean": item.mean,
            "stdev": item.stdev,
            "min_val": item.min_val,
            "max_val": item.max_val,
            "cpu": item.cpu,
            "cpl": item.cpl,
            "cpk": item.cpk,
            "is_integer": item.item_name in int_cols,
        }
        for item in items
    ]


@router.get("/lot/{lot_id}/top_fail")
def get_top_fail(
    lot_id: int,
    db: Session = Depends(get_db),
    top_n: int = Query(5),
):
    """获取Top Fail参数（用于右上角柱状图）"""
    # All Sites 的失效数据
    items = db.query(TestItem).filter(
        and_(
            TestItem.lot_id == lot_id,
            TestItem.site == 0,
            TestItem.fail_count > 0
        )
    ).order_by(TestItem.fail_count.desc()).limit(top_n).all()

    # 各Site的Top Fail
    sites = db.query(TestItem.site).filter(
        and_(TestItem.lot_id == lot_id, TestItem.site > 0)
    ).distinct().all()
    site_list = sorted([s[0] for s in sites])

    result = []
    for item in items:
        row = {
            "item_name": item.item_name,
            "fail_count": item.fail_count,
            "fail_rate": item.fail_rate,
            "sites": {}
        }
        # 查各Site的失效数
        for site in site_list:
            site_item = db.query(TestItem).filter(
                and_(
                    TestItem.lot_id == lot_id,
                    TestItem.item_name == item.item_name,
                    TestItem.site == site
                )
            ).first()
            if site_item:
                row["sites"][f"site{site}"] = site_item.fail_count
        result.append(row)

    return {"items": result, "sites": site_list}

@router.get("/lot/{lot_id}/bin_definitions")
def get_bin_definitions(lot_id: int, db: Session = Depends(get_db)):
    """获取Bin定义和Pass Bins"""
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot:
        raise HTTPException(status_code=404, detail="LOT不存在")

    bins = db.query(BinSummary).filter(
        and_(BinSummary.lot_id == lot_id, BinSummary.site == 0)
    ).all()

    # 读取Parquet获取bin定义
    if not lot.parquet_path:
        return {"pass_bins": [1, 2]}

    import pandas as pd
    try:
        df = pd.read_parquet(lot.parquet_path)
        all_bins = df['SOFT_BIN'].dropna().unique().astype(int).tolist()
    except Exception:
        all_bins = []

    # 暂时用bin汇总里数量最多的bin作为pass bin判断依据
    # 实际应从parsed.bin_definitions里读hard_bin=1的
    pass_bins = [1, 2]
    return {"pass_bins": pass_bins, "all_bins": all_bins}

@router.get("/lot/{lot_id}/wafer_bin_map")
def get_wafer_bin_map(
    lot_id: int,
    data_range: str = Query("final"),
    sites: str = Query("all"),
    db: Session = Depends(get_db)
):
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot or not lot.parquet_path:
        raise HTTPException(status_code=404, detail="数据不存在")

    import pandas as pd
    df = pd.read_parquet(lot.parquet_path)

    if lot.data_type != 'CP' or 'X_COORD' not in df.columns or 'Y_COORD' not in df.columns:
        return {"data": [], "has_map": False}

    df = df.dropna(subset=['X_COORD', 'Y_COORD', 'SOFT_BIN'])

    # Site过滤
    if sites != 'all':
        site_list = [int(s) for s in sites.split(',')]
        df = df[df['SITE_NUM'].isin(site_list)]

    # 找复测坐标
    df['key'] = df['X_COORD'].astype(int).astype(str) + ',' + df['Y_COORD'].astype(int).astype(str)
    counts = df['key'].value_counts()
    retest_keys = set(counts[counts > 1].index)

    # 按data_range去重
    if data_range == 'final':
        df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')
    elif data_range == 'original':
        df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='first')

    # 构造结果
    df['is_retest'] = df['key'].isin(retest_keys)
    
    result = []
    # 转换为 dict 列表，比 iterrows 快得多
    temp_df = df[['X_COORD', 'Y_COORD', 'SOFT_BIN', 'SITE_NUM', 'is_retest']].copy()
    temp_df.columns = ['x', 'y', 'bin', 'site', 'retest']
    temp_df['x'] = temp_df['x'].round().astype(int)
    temp_df['y'] = temp_df['y'].round().astype(int)
    temp_df['bin'] = temp_df['bin'].astype(int)
    temp_df['site'] = temp_df['site'].astype(int)
    
    result = temp_df.to_dict('records')

    return {"data": result, "has_map": True}


@router.get("/ink_rules")
def get_available_ink_rules():
    """Return metadata for all registered OSAT wafer ink rules."""
    from app.services.ink_rules import DEFAULT_INK_RULE_ID, list_ink_rules

    return {
        "default_rule_id": DEFAULT_INK_RULE_ID,
        "rules": list_ink_rules(),
    }


@router.get("/lot/{lot_id}/ink_preview")
def get_lot_ink_preview(
    lot_id: int,
    rule_id: str = Query("chipmore"),
    data_range: str = Query("final"),
    db: Session = Depends(get_db),
):
    """Evaluate an OSAT ink rule on the full wafer map of a CP lot."""
    from app.services.ink_rules import evaluate_ink_rule

    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot or not lot.parquet_path:
        raise HTTPException(status_code=404, detail="Lot or wafer data not found")

    if not os.path.exists(lot.parquet_path):
        raise HTTPException(status_code=404, detail="Wafer parquet file not found")

    df = pd.read_parquet(lot.parquet_path)
    if lot.data_type != "CP" or "X_COORD" not in df.columns or "Y_COORD" not in df.columns:
        raise HTTPException(status_code=400, detail="Ink rules require CP wafer map coordinates")

    df = df.dropna(subset=["X_COORD", "Y_COORD", "SOFT_BIN"])
    if data_range == "final":
        df = df.drop_duplicates(subset=["X_COORD", "Y_COORD"], keep="last")
    elif data_range == "original":
        df = df.drop_duplicates(subset=["X_COORD", "Y_COORD"], keep="first")

    coords = {
        (int(round(x)), int(round(y))): int(b)
        for x, y, b in zip(df["X_COORD"], df["Y_COORD"], df["SOFT_BIN"])
    }
    pass_bins = set(_get_pass_bins(lot_id, db))

    try:
        ink_result = evaluate_ink_rule(rule_id=rule_id, coords=coords, pass_bins=pass_bins)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    payload = ink_result.to_dict()
    payload["pass_bins"] = sorted(list(pass_bins))
    payload["data_range"] = data_range
    return payload


@router.get("/lot/{lot_id}/bin_summary")
def get_bin_summary(
    lot_id: int,
    data_range: str = Query("final"),
    sites: str = Query("all"),
    db: Session = Depends(get_db),
):
    """获取Bin汇总数据"""
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot:
        raise HTTPException(status_code=404, detail="LOT不存在")

    # 尝试从程序变更 (pgs_uploads) 进行完全匹配，读取 Summary 表里的 Bin Name
    bin_names_map = {}
    if lot.program and lot.product_name:
        from sqlalchemy import or_, func
        from app.models.pgs_upload import PgsUpload
        import json

        pgm_clean = lot.program.strip()
        if pgm_clean.lower().endswith(".pgs"):
            pgm_clean = pgm_clean[:-4]

        pgs = db.query(PgsUpload).filter(
            PgsUpload.product_name == lot.product_name,
            or_(
                PgsUpload.program_version == pgm_clean,
                PgsUpload.program_version == lot.program.strip()
            )
        ).first()

        if pgs and pgs.parsed_summary:
            try:
                summary_data = json.loads(pgs.parsed_summary)
                for entry in summary_data:
                    sb = entry.get("sw_bin")
                    bname = entry.get("bin_name")
                    if sb is not None and bname:
                        bin_names_map[int(sb)] = str(bname)
            except Exception as e:
                print(f"[get_bin_summary] Error loading pgs summary: {e}")

    query = db.query(BinSummary).filter(
        and_(
            BinSummary.lot_id == lot_id,
            BinSummary.site == 0,
            BinSummary.data_range == data_range
        )
    ).order_by(BinSummary.count.desc())

    bins_all = query.all()

    # 获取所有site列表
    all_sites_query = db.query(BinSummary.site).filter(
        and_(
            BinSummary.lot_id == lot_id,
            BinSummary.site > 0,
            BinSummary.data_range == data_range
        )
    ).distinct().all()
    all_site_list = sorted([s[0] for s in all_sites_query])

    # 按sites参数过滤
    if sites != 'all':
        site_filter = [int(s) for s in sites.split(',')]
    else:
        site_filter = all_site_list if all_site_list else [0]

    result = []
    for b in bins_all:
        custom_name = bin_names_map.get(b.bin_number)
        row = {
            "bin_number": b.bin_number,
            "bin_name": custom_name if custom_name else b.bin_name,
            "all_site_count": b.count,
            "all_site_pct": b.percentage,
            "comment": b.comment,
            "sites": {}
        }
        for site in site_filter:
            site_bin = db.query(BinSummary).filter(
                and_(
                    BinSummary.lot_id == lot_id,
                    BinSummary.bin_number == b.bin_number,
                    BinSummary.site == site,
                    BinSummary.data_range == data_range
                )
            ).first()
            if site_bin:
                row["sites"][f"site{site}"] = {
                    "count": site_bin.count,
                    "pct": site_bin.percentage
                }
        result.append(row)

    return {"bins": result, "sites": site_filter, "all_sites": all_site_list}

class BinCommentUpdate(BaseModel):
    bin_number: int
    comment: str

@router.post("/lot/{lot_id}/bin_comment")
def update_bin_comment(
    lot_id: int,
    data: BinCommentUpdate,
    db: Session = Depends(get_db),
):
    """更新Bin的备注信息"""
    bins = db.query(BinSummary).filter(
        and_(
            BinSummary.lot_id == lot_id,
            BinSummary.bin_number == data.bin_number
        )
    ).all()
    
    for b in bins:
        b.comment = data.comment
    db.commit()
    return {"status": "success"}

class BinNameItem(BaseModel):
    bin_number: int
    bin_name: str

class BinNamesUpdate(BaseModel):
    names: list[BinNameItem]

@router.post("/lot/{lot_id}/bin_names")
def update_bin_names(
    lot_id: int,
    data: BinNamesUpdate,
    db: Session = Depends(get_db),
):
    """批量更新Bin的名称，并保存到程序缓存库"""
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot:
        raise HTTPException(status_code=404, detail="LOT不存在")

    for item in data.names:
        # 1. 更新当前 Lot 的 BinSummary 名称
        bins = db.query(BinSummary).filter(
            and_(
                BinSummary.lot_id == lot_id,
                BinSummary.bin_number == item.bin_number
            )
        ).all()
        for b in bins:
            b.bin_name = item.bin_name
        
        # 2. 如果有程序名，则保存到程序缓存库 program_bin_names
        if lot.program:
            prog_rec = db.query(ProgramBinName).filter(
                and_(
                    ProgramBinName.program == lot.program,
                    ProgramBinName.bin_number == item.bin_number
                )
            ).first()
            if prog_rec:
                prog_rec.bin_name = item.bin_name
            else:
                prog_rec = ProgramBinName(
                    program=lot.program,
                    bin_number=item.bin_number,
                    bin_name=item.bin_name
                )
                db.add(prog_rec)

    db.commit()
    return {"status": "success"}

@router.get("/lot/{lot_id}/retest_analysis")
def get_retest_analysis(
    lot_id: int,
    sites: str = Query("all"),
    db: Session = Depends(get_db),
):
    """Analyze retest bin transitions and unretested fail dies."""
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot or not lot.parquet_path:
        raise HTTPException(status_code=404, detail="Lot data not found")

    import pandas as pd
    from collections import defaultdict

    df = pd.read_parquet(lot.parquet_path)

    empty_totals = {
        "total_retest_dies": 0,
        "fail_to_pass": 0,
        "pass_to_fail": 0,
        "fail_to_fail": 0,
        "fail_to_fail_change": 0,
        "fail_to_fail_same": 0,
        "pass_to_pass": 0,
        "unretested_fail": 0,
    }

    if 'X_COORD' not in df.columns or 'Y_COORD' not in df.columns:
        return {
            "has_retest": False,
            "details": [],
            "summary": [],
            "unretested_summary": [],
            "unretested_details": [],
            "totals": empty_totals,
        }

    df = df.dropna(subset=['X_COORD', 'Y_COORD', 'SOFT_BIN'])

    # Track full wafer test count per coordinate before site filtering
    full_coord_counts = df.groupby(['X_COORD', 'Y_COORD']).size().to_dict()

    # Apply site filter
    if sites != 'all':
        site_list = [int(s) for s in sites.split(',')]
        df = df[df['SITE_NUM'].isin(site_list)]

    pass_bins = set(_get_pass_bins(lot_id, db))

    # Group by wafer coordinate to separate retested dies and unretested fail dies
    coord_groups = df.groupby(['X_COORD', 'Y_COORD'])
    retest_details = []
    unretested_details = []
    unretested_counts = defaultdict(int)

    for (x, y), group in coord_groups:
        if len(group) < 2:
            if full_coord_counts.get((x, y), len(group)) == 1:
                first = group.iloc[0]
                first_bin = int(first['SOFT_BIN'])
                first_site = int(first['SITE_NUM'])
                if first_bin not in pass_bins:
                    unretested_counts[first_bin] += 1
                    unretested_details.append({
                        "x": int(x),
                        "y": int(y),
                        "site": first_site,
                        "bin": first_bin,
                    })
            continue

        first = group.iloc[0]
        last = group.iloc[-1]

        first_bin = int(first['SOFT_BIN'])
        last_bin = int(last['SOFT_BIN'])
        first_site = int(first['SITE_NUM'])
        last_site = int(last['SITE_NUM'])

        retest_details.append({
            "x": int(x),
            "y": int(y),
            "first_site": first_site,
            "first_bin": first_bin,
            "last_site": last_site,
            "last_bin": last_bin,
            "site_changed": first_site != last_site,
            "retest_count": len(group) - 1,
        })

    unretested_summary = [
        {"bin": b, "count": cnt}
        for b, cnt in sorted(unretested_counts.items(), key=lambda item: (-item[1], item[0]))
    ]

    if not retest_details:
        empty_totals["unretested_fail"] = len(unretested_details)
        return {
            "has_retest": False,
            "details": [],
            "summary": [],
            "unretested_summary": unretested_summary,
            "unretested_details": unretested_details,
            "totals": empty_totals,
        }

    def get_direction(fb, lb):
        fb_pass = fb in pass_bins
        lb_pass = lb in pass_bins
        if fb_pass and lb_pass:
            return "pass_pass"
        elif not fb_pass and lb_pass:
            return "fail_pass"
        elif fb_pass and not lb_pass:
            return "pass_fail"
        else:
            return "fail_fail"

    # Aggregate bin transition counts by (first_bin, last_bin)
    transfer_counts = defaultdict(int)
    for d in retest_details:
        key = (d['first_bin'], d['last_bin'])
        transfer_counts[key] += 1

    summary = []
    for (fb, lb), cnt in sorted(transfer_counts.items(), key=lambda x: (-x[1], x[0][0])):
        summary.append({
            "from_bin": fb,
            "to_bin": lb,
            "count": cnt,
            "direction": get_direction(fb, lb),
            "no_change": fb == lb,
        })

    # Calculate direction totals
    directions = [get_direction(d['first_bin'], d['last_bin']) for d in retest_details]
    fail_to_pass = directions.count("fail_pass")
    pass_to_fail = directions.count("pass_fail")
    fail_to_fail = directions.count("fail_fail")
    pass_to_pass = directions.count("pass_pass")
    fail_to_fail_change = sum(1 for d in retest_details if get_direction(d['first_bin'], d['last_bin']) == "fail_fail" and d['first_bin'] != d['last_bin'])
    fail_to_fail_same = sum(1 for d in retest_details if get_direction(d['first_bin'], d['last_bin']) == "fail_fail" and d['first_bin'] == d['last_bin'])

    totals = {
        "total_retest_dies": len(retest_details),
        "fail_to_pass": fail_to_pass,
        "pass_to_fail": pass_to_fail,
        "fail_to_fail": fail_to_fail,
        "fail_to_fail_change": fail_to_fail_change,
        "fail_to_fail_same": fail_to_fail_same,
        "pass_to_pass": pass_to_pass,
        "unretested_fail": len(unretested_details),
    }

    return {
        "has_retest": True,
        "details": retest_details,
        "summary": summary,
        "unretested_summary": unretested_summary,
        "unretested_details": unretested_details,
        "totals": totals,
    }

def _get_pass_bins(lot_id: int, db) -> list:
    """Infer pass bins from bin_summary, defaulting to [1, 2]."""
    from app.models.bin_summary import BinSummary
    from sqlalchemy import and_
    bins = db.query(BinSummary).filter(
        and_(BinSummary.lot_id == lot_id,
             BinSummary.site == 0)
    ).order_by(BinSummary.count.desc()).all()
    # Default standard pass bins are 1 and 2
    pass_bins = {1, 2}
    if bins:
        total = sum(b.count for b in bins)
        if total > 0:
            for b in bins:
                if b.count / total > 0.3:
                    pass_bins.add(b.bin_number)
                if b.bin_name and 'pass' in b.bin_name.lower():
                    pass_bins.add(b.bin_number)
    return sorted(list(pass_bins))


@router.get("/lot/{lot_id}/coord_fail_compare")
def get_coord_fail_compare(
    lot_id: int,
    x: int = Query(...),
    y: int = Query(...),
    sites: str = Query("all"),
    db: Session = Depends(get_db),
):
    """
    Compare failed item values across all test runs (including retests, without
    deduplication) at a given (X, Y) wafer coordinate. Used by the retest
    analysis detail panel to inspect before/after failure data.
    """
    import json
    import pyarrow.parquet as pq

    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot or not lot.parquet_path or not os.path.exists(lot.parquet_path):
        raise HTTPException(status_code=404, detail="Data file not found on server")

    try:
        parquet_file = pq.ParquetFile(lot.parquet_path)
        available_cols = set(parquet_file.schema.names)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read Parquet schema: {e}")

    if 'X_COORD' not in available_cols or 'Y_COORD' not in available_cols:
        return {"x": x, "y": y, "pass_bins": [], "runs": []}

    pass_bins = _get_pass_bins(lot_id, db)

    # Per-item limits: DB TestItem (site=0) overridden by saved custom limits
    # (custom entries fall back to the original limit when a side is None)
    items = db.query(TestItem).filter(
        and_(TestItem.lot_id == lot_id, TestItem.site == 0)
    ).order_by(TestItem.item_number).all()

    limits = {}
    for it in items:
        if it.item_name in available_cols:
            limits[it.item_name] = {
                "item_number": it.item_number,
                "ll": it.lower_limit,
                "ul": it.upper_limit,
            }

    custom_limits_path = os.path.join(CUSTOM_LIMITS_DIR, f"lot_{lot_id}.json")
    if os.path.exists(custom_limits_path):
        try:
            with open(custom_limits_path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            for entry in saved:
                name = entry.get("item_name")
                if name and name in limits:
                    ll_new = entry.get("ll_new")
                    ul_new = entry.get("ul_new")
                    if ll_new is not None:
                        limits[name]["ll"] = ll_new
                    if ul_new is not None:
                        limits[name]["ul"] = ul_new
        except Exception:
            pass

    cols_to_load = ['X_COORD', 'Y_COORD']
    if 'SITE_NUM' in available_cols:
        cols_to_load.append('SITE_NUM')
    if 'SOFT_BIN' in available_cols:
        cols_to_load.append('SOFT_BIN')
    for name in limits:
        if name not in cols_to_load:
            cols_to_load.append(name)

    try:
        df = pd.read_parquet(lot.parquet_path, columns=cols_to_load)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read Parquet data: {e}")

    x_series = pd.to_numeric(df['X_COORD'], errors='coerce')
    y_series = pd.to_numeric(df['Y_COORD'], errors='coerce')
    matched = df[(x_series == x) & (y_series == y)]

    # Apply the same site filter as the retest analysis view
    if sites != 'all' and 'SITE_NUM' in matched.columns:
        site_list = [int(s) for s in sites.split(',')]
        matched = matched[pd.to_numeric(matched['SITE_NUM'], errors='coerce').isin(site_list)]

    runs = []
    for run_index, (_, row) in enumerate(matched.iterrows(), start=1):
        fails = []
        for name, lim in limits.items():
            val = pd.to_numeric(row.get(name), errors='coerce')
            if pd.isna(val):
                continue
            ll = lim["ll"]
            ul = lim["ul"]
            fail_type = None
            if ll is not None and float(val) < float(ll):
                fail_type = "under"
            elif ul is not None and float(val) > float(ul):
                fail_type = "over"
            if fail_type is None:
                continue
            fails.append({
                "item_number": lim["item_number"],
                "item_name": name,
                "value": float(val),
                "lower_limit": ll,
                "upper_limit": ul,
                "fail_type": fail_type,
            })
        site_val = row.get('SITE_NUM')
        bin_val = row.get('SOFT_BIN')
        runs.append({
            "run_index": run_index,
            "site": int(site_val) if pd.notna(site_val) else None,
            "soft_bin": int(bin_val) if pd.notna(bin_val) else None,
            "pass": (int(bin_val) in pass_bins) if pd.notna(bin_val) else None,
            "fails": fails,
        })

    return {"x": x, "y": y, "pass_bins": pass_bins, "runs": runs}


@router.get("/lot/{lot_id}/param_data")
def get_param_data(
    lot_id: int,
    param_name: str = Query(...),
    filter_type: str = Query("all"),
    sigma: float = Query(3.0),
    sites: str = Query("all"),
    data_range: str = Query("final"),
    custom_min: Optional[float] = Query(None),
    custom_max: Optional[float] = Query(None),
    custom_ll: Optional[float] = Query(None),
    custom_ul: Optional[float] = Query(None),
    db: Session = Depends(get_db),
):
    """
    获取单个参数的原始数据（用于直方图/Scatter/WaferMap）
    filter_type: all / robust / filter_by_limit / filter_by_sigma / custom
    sites: all 或 逗号分隔的site编号 如 "1,2"
    data_range: final / original / all
    """
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot or not lot.parquet_path or not os.path.exists(lot.parquet_path):
        raise HTTPException(status_code=404, detail="Data file not found on server")

    # 读取Parquet (仅读取需要的列，极大提升I/O速度)
    try:
        import pyarrow.parquet as pq
        parquet_file = pq.ParquetFile(lot.parquet_path)
        available_cols = parquet_file.schema.names
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取Parquet Schema失败: {e}")

    if param_name not in available_cols:
        raise HTTPException(status_code=404, detail=f"参数 {param_name} 不存在")

    cols_to_load = [param_name, 'SITE_NUM']
    if 'X_COORD' in available_cols:
        cols_to_load.append('X_COORD')
    if 'Y_COORD' in available_cols:
        cols_to_load.append('Y_COORD')
    if 'SOFT_BIN' in available_cols:
        cols_to_load.append('SOFT_BIN')

    try:
        df = pd.read_parquet(lot.parquet_path, columns=cols_to_load)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取数据失败: {e}")

    # 坐标去重：若存在坐标则进行 de-duplication
    if lot.data_type == 'CP' and 'X_COORD' in df.columns and 'Y_COORD' in df.columns:
        if data_range == 'final':
            df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')
        elif data_range == 'original':
            df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='first')

    # Filter by PASS if requested
    if filter_type == 'pass' and 'SOFT_BIN' in df.columns:
        df = df[pd.to_numeric(df['SOFT_BIN'], errors='coerce').fillna(-1).astype(int).isin([1, 2])].copy()

    # Site筛选
    if sites != 'all':
        site_list = [int(s) for s in sites.split(',')]
        df = df[df['SITE_NUM'].isin(site_list)]

    # 获取参数的limit
    item = db.query(TestItem).filter(
        and_(
            TestItem.lot_id == lot_id,
            TestItem.item_name == param_name,
            TestItem.site == 0
        )
    ).first()
    ll = item.lower_limit if item else None
    ul = item.upper_limit if item else None
    unit = item.unit if item else ''

    if filter_type == 'custom':
        if custom_ll is not None:
            ll = custom_ll
        if custom_ul is not None:
            ul = custom_ul

    # 应用Filter
    from app.services.stats import apply_filter, calc_param_stats

    result_data = []

    # ── 先计算 All Sites (site=0) ─────────────────────────
    all_values = df[param_name].dropna().values.astype(float)
    if filter_type == 'filter_by_sigma' and len(all_values) > 1:
        mean_val = np.mean(all_values)
        std_val = np.std(all_values, ddof=1)
        ll = float(mean_val - sigma * std_val)
        ul = float(mean_val + sigma * std_val)

    filtered_all = apply_filter(all_values, filter_type, ll, ul, sigma, custom_min, custom_max)
    all_stats = calc_param_stats(filtered_all, ll, ul, len(filtered_all))

    # 用 All Sites 过滤后数据计算全局统一 bin edges
    # 所有 Site 的直方图共用这套 edges，确保 X 轴对齐
    from app.services.stats import calc_hist_edges
    global_edges, exceeds_limit, ll_bin_index, ul_bin_index = calc_hist_edges(filtered_all, ll, ul)

    NUM_BINS = len(global_edges) - 1  # 实际 bin 数量（非均匀时仍为50）
    global_edges_list = [round(float(e), 6) for e in global_edges.tolist()]

    # ── 计算ALL(site=0)聚合的 histogram / scatter / wafer_map ──
    # histogram：用全局 edges 分箱
    if len(filtered_all) > 0:
        all_hist, _ = np.histogram(filtered_all, bins=global_edges)
        all_histogram = {"counts": all_hist.tolist(), "edges": global_edges_list}
    else:
        all_histogram = {"counts": [0] * NUM_BINS, "edges": global_edges_list}

    # scatter：用过滤后的全部数据（带坐标），idx 用全局序号
    # Helper for fail_data scatter filtering (out-of-limit values only)
    def _is_fail_val(v: float) -> bool:
        return (ll is not None and v < ll) or (ul is not None and v > ul)

    all_scatter = []
    all_wafer_map = []
    if 'X_COORD' in df.columns and 'Y_COORD' in df.columns:
        coord_df = df[[param_name, 'SITE_NUM', 'X_COORD', 'Y_COORD']].dropna(subset=[param_name])
        # 坐标去重已在上面完成，这里直接用
        for i, (idx, row) in enumerate(coord_df.iterrows()):
            val_f = float(row[param_name])
            if filter_type != 'fail_data' or _is_fail_val(val_f):
                all_scatter.append({"idx": int(i), "val": val_f})
            all_wafer_map.append({"x": int(row['X_COORD']), "y": int(row['Y_COORD']), "val": val_f, "site": int(row['SITE_NUM'])})
        # 散点图最值下采样
        target_points = 2000
        if len(all_scatter) > target_points:
            num_buckets = target_points // 2
            bucket_size = max(1, len(all_scatter) // num_buckets)
            downsampled = []
            for i in range(0, len(all_scatter), bucket_size):
                chunk = all_scatter[i:i+bucket_size]
                if not chunk:
                    continue
                min_point = min(chunk, key=lambda p: p["val"])
                max_point = max(chunk, key=lambda p: p["val"])
                if min_point["idx"] < max_point["idx"]:
                    downsampled.append(min_point)
                    downsampled.append(max_point)
                elif min_point["idx"] > max_point["idx"]:
                    downsampled.append(max_point)
                    downsampled.append(min_point)
                else:
                    downsampled.append(min_point)
            all_scatter = downsampled
    else:
        # 无坐标：仅 scatter，无 wafer_map
        valid_all_series = df[param_name].dropna()
        if filter_type == 'fail_data':
            all_scatter = [{"idx": int(i), "val": float(v)} for i, v in enumerate(valid_all_series.values) if _is_fail_val(float(v))]
        else:
            all_scatter = [{"idx": int(i), "val": float(v)} for i, v in enumerate(valid_all_series.values)]
        target_points = 2000
        if len(all_scatter) > target_points:
            num_buckets = target_points // 2
            bucket_size = max(1, len(all_scatter) // num_buckets)
            downsampled = []
            for i in range(0, len(all_scatter), bucket_size):
                chunk = all_scatter[i:i+bucket_size]
                if not chunk:
                    continue
                min_point = min(chunk, key=lambda p: p["val"])
                max_point = max(chunk, key=lambda p: p["val"])
                if min_point["idx"] < max_point["idx"]:
                    downsampled.append(min_point)
                    downsampled.append(max_point)
                elif min_point["idx"] > max_point["idx"]:
                    downsampled.append(max_point)
                    downsampled.append(min_point)
                else:
                    downsampled.append(min_point)
            all_scatter = downsampled

    result_data.append({
        "site": 0,
        "histogram": all_histogram,
        "scatter": all_scatter,
        "wafer_map": all_wafer_map,
        "stats": all_stats,
    })

    # ── 再按 Site 分组 ────────────────────────────────────
    site_groups = df.groupby('SITE_NUM')

    for site_num, site_df in site_groups:
        values = site_df[param_name].dropna().values.astype(float)
        filtered = apply_filter(values, filter_type, ll, ul, sigma, custom_min, custom_max)

        # Scatter数据：使用向量化列表推导式，比 iterrows 快 40 倍以上
        valid_series = site_df[param_name].dropna()
        if filter_type == 'fail_data':
            scatter = [{"idx": int(i), "val": float(v)} for i, v in zip(valid_series.index, valid_series.values) if _is_fail_val(float(v))]
        else:
            scatter = [{"idx": int(i), "val": float(v)} for i, v in zip(valid_series.index, valid_series.values)]
        
        # 散点图最值下采样：如果点数超过 2000，使用分桶最值抽样，保留 100% 异常值同时缩减数据量
        target_points = 2000
        if len(scatter) > target_points:
            num_buckets = target_points // 2
            bucket_size = max(1, len(scatter) // num_buckets)
            downsampled = []
            for i in range(0, len(scatter), bucket_size):
                chunk = scatter[i:i+bucket_size]
                if not chunk:
                    continue
                min_point = min(chunk, key=lambda p: p["val"])
                max_point = max(chunk, key=lambda p: p["val"])
                if min_point["idx"] < max_point["idx"]:
                    downsampled.append(min_point)
                    downsampled.append(max_point)
                elif min_point["idx"] > max_point["idx"]:
                    downsampled.append(max_point)
                    downsampled.append(min_point)
                else:
                    downsampled.append(min_point)
            scatter = downsampled

        # WaferMap数据：使用向量化列表推导式，比 iterrows 快 400 倍以上
        wafer_map = []
        if 'X_COORD' in site_df.columns and 'Y_COORD' in site_df.columns:
            valid_df = site_df[[param_name, 'X_COORD', 'Y_COORD']].dropna()
            if not valid_df.empty:
                wafer_map = [
                    {"x": int(x), "y": int(y), "val": float(v)} 
                    for v, x, y in zip(valid_df[param_name], valid_df['X_COORD'], valid_df['Y_COORD'])
                ]

        # 直方图：使用全局 edges 分箱
        if len(filtered) > 0:
            hist, _ = np.histogram(filtered, bins=global_edges)
            histogram = {
                "counts": hist.tolist(),
                "edges": global_edges_list,
            }
        else:
            histogram = {"counts": [0] * NUM_BINS, "edges": global_edges_list}

        stats = calc_param_stats(filtered, ll, ul, len(filtered))

        result_data.append({
            "site": int(site_num),
            "histogram": histogram,
            "scatter": scatter,
            "wafer_map": wafer_map,
            "stats": stats,
        })

    return {
        "param_name": param_name,
        "unit": unit,
        "lower_limit": ll,
        "upper_limit": ul,
        "filter_type": filter_type,
        "data_range": data_range,
        "global_edges": global_edges_list,
        "exceeds_limit": exceeds_limit,
        "ll_bin_index": ll_bin_index,
        "ul_bin_index": ul_bin_index,
        "sites": result_data,
    }


@router.get("/lot/{lot_id}/coord_params")
def get_coord_params(
    lot_id: int,
    x: int = Query(...),
    y: int = Query(...),
    param_names: str = Query(""),
    db: Session = Depends(get_db),
):
    """
    Fetch all test run values (including retests, without deduplication) at a given (X, Y)
    wafer coordinate for the specified parameter names.
    """
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot or not lot.parquet_path or not os.path.exists(lot.parquet_path):
        raise HTTPException(status_code=404, detail="Data file not found on server")

    try:
        import pyarrow.parquet as pq
        parquet_file = pq.ParquetFile(lot.parquet_path)
        available_cols = set(parquet_file.schema.names)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read Parquet schema: {e}")

    if 'X_COORD' not in available_cols or 'Y_COORD' not in available_cols:
        return {"x": x, "y": y, "test_count": 0, "runs": []}

    requested = []
    seen = set()
    for raw_name in param_names.split(","):
        name = raw_name.strip()
        if name and name not in seen:
            seen.add(name)
            requested.append(name)

    valid_param_cols = [p for p in requested if p in available_cols]
    cols_to_load = ['X_COORD', 'Y_COORD']
    if 'SITE_NUM' in available_cols:
        cols_to_load.append('SITE_NUM')
    if 'SOFT_BIN' in available_cols:
        cols_to_load.append('SOFT_BIN')
    for p in valid_param_cols:
        if p not in cols_to_load:
            cols_to_load.append(p)

    try:
        df = pd.read_parquet(lot.parquet_path, columns=cols_to_load)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read Parquet data: {e}")

    x_series = pd.to_numeric(df['X_COORD'], errors='coerce')
    y_series = pd.to_numeric(df['Y_COORD'], errors='coerce')
    matched = df[(x_series == x) & (y_series == y)]

    runs = []
    for run_idx, (_, row) in enumerate(matched.iterrows(), start=1):
        site_val = None
        if 'SITE_NUM' in matched.columns and pd.notna(row['SITE_NUM']):
            try:
                site_val = int(row['SITE_NUM'])
            except Exception:
                site_val = None

        soft_bin_val = None
        if 'SOFT_BIN' in matched.columns and pd.notna(row['SOFT_BIN']):
            try:
                soft_bin_val = int(row['SOFT_BIN'])
            except Exception:
                soft_bin_val = None

        vals = {}
        for p in requested:
            if p in valid_param_cols and pd.notna(row[p]):
                try:
                    fv = float(row[p])
                    vals[p] = fv if np.isfinite(fv) else None
                except Exception:
                    vals[p] = None
            else:
                vals[p] = None

        runs.append({
            "run_index": run_idx,
            "site": site_val,
            "soft_bin": soft_bin_val,
            "values": vals,
        })

    return {
        "x": x,
        "y": y,
        "test_count": len(runs),
        "runs": runs,
    }


@router.get("/lot/{lot_id}/trim_step_data")
def get_trim_step_data(
    lot_id: int,
    base_param: str = Query(...),
    step_mode: str = Query("actual", description="Step mode: 'actual' or 'scan'"),
    pre_param: Optional[str] = Query(None),
    pre_bit_param: Optional[str] = Query(None),
    post_param: Optional[str] = Query(None),
    post_bit_param: Optional[str] = Query(None),
    target_param: Optional[str] = Query(None),
    param_names: Optional[str] = Query(None, description="Comma-separated step parameter names"),
    filter_type: str = Query("all"),
    sigma: float = Query(3.0),
    data_range: str = Query("final"),
    custom_min: Optional[float] = Query(None),
    custom_max: Optional[float] = Query(None),
    custom_ll: Optional[float] = Query(None),
    custom_ul: Optional[float] = Query(None),
    db: Session = Depends(get_db),
):
    """
    Fetch multi-step trim parameter data and per-die curves for Trim Step Mode.
    Supports both Actual Trim Step aggregation (pre/post/bit) and Scan Step mode.
    filter_type: all / robust / filter_by_limit / filter_by_sigma / custom
    data_range: final / original / all
    """
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot or not lot.parquet_path:
        raise HTTPException(status_code=404, detail="Data file not found")

    # Read Parquet schema to inspect available columns
    try:
        import pyarrow.parquet as pq
        parquet_file = pq.ParquetFile(lot.parquet_path)
        available_cols = set(parquet_file.schema.names)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read Parquet Schema: {e}")

    from app.services.stats import apply_filter, calc_param_stats

    # Check if actual step mode is requested or can be used
    if step_mode == "actual" and (pre_param or post_param or post_bit_param):
        # ── 1. Actual Trim Step Mode (Pre / Post / Bit aggregation) ──
        pre_col = pre_param if pre_param in available_cols else None
        pre_bit_col = pre_bit_param if pre_bit_param in available_cols else None
        post_col = post_param if post_param in available_cols else None
        post_bit_col = post_bit_param if post_bit_param in available_cols else None
        target_col = target_param if target_param in available_cols else None

        needed_cols = [c for c in [pre_col, pre_bit_col, post_col, post_bit_col, target_col] if c]
        if not needed_cols:
            raise HTTPException(status_code=404, detail="Specified trim parameters not found in data")

        cols_to_load = list(needed_cols)
        for extra in ['SITE_NUM', 'X_COORD', 'Y_COORD', 'SOFT_BIN']:
            if extra in available_cols and extra not in cols_to_load:
                cols_to_load.append(extra)

        try:
            df = pd.read_parquet(lot.parquet_path, columns=cols_to_load)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to read parquet data: {e}")

        # Deduplication for CP coordinate data
        if lot.data_type == 'CP' and 'X_COORD' in df.columns and 'Y_COORD' in df.columns:
            if data_range == 'final':
                df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')
            elif data_range == 'original':
                df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='first')

        # Filter PASS dies if requested
        if filter_type == 'pass' and 'SOFT_BIN' in df.columns:
            df = df[pd.to_numeric(df['SOFT_BIN'], errors='coerce').fillna(-1).astype(int).isin([1, 2])].copy()

        # Available sites
        sites_list = []
        if 'SITE_NUM' in df.columns:
            sites_list = sorted([int(s) for s in df['SITE_NUM'].unique() if pd.notna(s)])

        # Query TestItem metadata for pre and post
        test_items = db.query(TestItem).filter(
            and_(
                TestItem.lot_id == lot_id,
                TestItem.item_name.in_([c for c in [pre_param, post_param] if c]),
                TestItem.site == 0
            )
        ).all()
        item_map = {it.item_name: it for it in test_items}
        pre_it = item_map.get(pre_param)
        post_it = item_map.get(post_param)

        unit = (pre_it.unit if pre_it and pre_it.unit else "") or (post_it.unit if post_it and post_it.unit else "")
        ll = pre_it.lower_limit if pre_it else (post_it.lower_limit if post_it else None)
        ul = pre_it.upper_limit if pre_it else (post_it.upper_limit if post_it else None)

        if filter_type == 'custom':
            if custom_ll is not None:
                ll = custom_ll
            if custom_ul is not None:
                ul = custom_ul

        # Determine step indices present in data
        post_steps = []
        if post_bit_col and post_bit_col in df.columns:
            post_steps = sorted([int(x) for x in df[post_bit_col].dropna().unique()])
        elif post_col:
            post_steps = [1]

        step_indices = sorted(list(set([0] + post_steps)))
        steps_result = []

        for st in step_indices:
            if st == 0 and pre_col:
                st_name = pre_col
                item_number = pre_it.item_number if pre_it else 1
                step_vals = df[pre_col].dropna().values.astype(float)
                filtered_all = apply_filter(step_vals, filter_type, ll, ul, sigma, custom_min, custom_max)
                all_stats = calc_param_stats(filtered_all, ll, ul, len(filtered_all))
                pre_mean = all_stats.get("mean")
                post_mean = None
                all_mean = 0.0

                all_stats["pre_mean"] = pre_mean
                all_stats["post_mean"] = post_mean
                all_stats["all_mean"] = all_mean
                all_stats["delta_mean"] = all_mean

                stats_by_site = {}
                if 'SITE_NUM' in df.columns:
                    for s in sites_list:
                        s_df = df[df['SITE_NUM'] == s]
                        if pre_col in s_df.columns:
                            s_vals = s_df[pre_col].dropna().values.astype(float)
                            s_filtered = apply_filter(s_vals, filter_type, ll, ul, sigma, custom_min, custom_max)
                            s_st = calc_param_stats(s_filtered, ll, ul, len(s_filtered))
                            s_st["pre_mean"] = s_st.get("mean")
                            s_st["post_mean"] = None
                            s_st["all_mean"] = 0.0
                            s_st["delta_mean"] = 0.0
                            stats_by_site[s] = s_st
                        else:
                            stats_by_site[s] = None
            else:
                st_name = f"{post_param or base_param} (Step {st})"
                item_number = post_it.item_number if post_it else (pre_it.item_number if pre_it else st + 1)
                
                mask = (df[post_bit_col] == st) if post_bit_col else pd.Series(True, index=df.index)
                st_df = df[mask]
                
                # Pre stats for dies trimmed to this step
                pre_step_vals = st_df[pre_col].dropna().values.astype(float) if (pre_col and pre_col in st_df.columns) else np.array([])
                pre_filtered = apply_filter(pre_step_vals, filter_type, ll, ul, sigma, custom_min, custom_max)
                pre_stats = calc_param_stats(pre_filtered, ll, ul, len(pre_filtered))
                
                # Post stats for dies trimmed to this step
                post_step_vals = st_df[post_col].dropna().values.astype(float) if (post_col and post_col in st_df.columns) else np.array([])
                post_filtered = apply_filter(post_step_vals, filter_type, ll, ul, sigma, custom_min, custom_max)
                post_stats = calc_param_stats(post_filtered, ll, ul, len(post_filtered))
                
                all_stats = post_stats
                pre_mean = pre_stats.get("mean")
                post_mean = post_stats.get("mean")
                all_mean = round(post_mean - pre_mean, 6) if (post_mean is not None and pre_mean is not None) else None

                all_stats["pre_mean"] = pre_mean
                all_stats["post_mean"] = post_mean
                all_stats["all_mean"] = all_mean
                all_stats["delta_mean"] = all_mean

                stats_by_site = {}
                if 'SITE_NUM' in df.columns:
                    for s in sites_list:
                        s_df = st_df[st_df['SITE_NUM'] == s]
                        if post_col and post_col in s_df.columns:
                            s_pre_vals = s_df[pre_col].dropna().values.astype(float) if (pre_col and pre_col in s_df.columns) else np.array([])
                            s_pre_filt = apply_filter(s_pre_vals, filter_type, ll, ul, sigma, custom_min, custom_max)
                            s_pre_stats = calc_param_stats(s_pre_filt, ll, ul, len(s_pre_filt))
                            
                            s_post_vals = s_df[post_col].dropna().values.astype(float)
                            s_post_filt = apply_filter(s_post_vals, filter_type, ll, ul, sigma, custom_min, custom_max)
                            s_post_stats = calc_param_stats(s_post_filt, ll, ul, len(s_post_filt))
                            
                            s_p_m = s_pre_stats.get("mean")
                            s_pt_m = s_post_stats.get("mean")
                            s_d_m = round(s_pt_m - s_p_m, 6) if (s_pt_m is not None and s_p_m is not None) else None
                            
                            s_post_stats["pre_mean"] = s_p_m
                            s_post_stats["post_mean"] = s_pt_m
                            s_post_stats["all_mean"] = s_d_m
                            s_post_stats["delta_mean"] = s_d_m
                            stats_by_site[s] = s_post_stats
                        else:
                            stats_by_site[s] = None

            steps_result.append({
                "step_index": st,
                "item_number": item_number,
                "param_name": st_name,
                "unit": unit,
                "lower_limit": ll,
                "upper_limit": ul,
                "pre_mean": pre_mean,
                "post_mean": post_mean,
                "all_mean": all_mean,
                "delta_mean": all_mean,
                "pre_min": (pre_stats if st > 0 else all_stats).get("min_val"),
                "pre_max": (pre_stats if st > 0 else all_stats).get("max_val"),
                "stats_all": all_stats,
                "stats_by_site": stats_by_site
            })

        # Build per-die curves
        curves = []
        fail_dies = []
        has_coords = ('X_COORD' in df.columns and 'Y_COORD' in df.columns)
        has_site = ('SITE_NUM' in df.columns)

        for row_idx, (df_idx, row) in enumerate(df.iterrows()):
            site_num = int(row['SITE_NUM']) if (has_site and pd.notna(row['SITE_NUM'])) else 1
            x_c = int(row['X_COORD']) if (has_coords and pd.notna(row['X_COORD'])) else None
            y_c = int(row['Y_COORD']) if (has_coords and pd.notna(row['Y_COORD'])) else None

            points = []
            pre_val = float(row[pre_col]) if (pre_col and pd.notna(row[pre_col])) else None
            # Step 0
            points.append([0, 0.0 if pre_val is not None else None])

            # Other steps (delta = post - pre)
            post_st = int(row[post_bit_col]) if (post_bit_col and pd.notna(row[post_bit_col])) else None
            post_val = float(row[post_col]) if (post_col and pd.notna(row[post_col])) else None
            pre_bit_val = int(row[pre_bit_col]) if (pre_bit_col and pd.notna(row[pre_bit_col])) else None
            for st in step_indices:
                if st == 0:
                    continue
                if post_st == st and post_val is not None and pre_val is not None:
                    delta_val = round(post_val - pre_val, 6)
                    points.append([st, delta_val])
                else:
                    points.append([st, None])

            curves.append({
                "die_id": row_idx,
                "site": site_num,
                "x_coord": x_c,
                "y_coord": y_c,
                "points": points
            })

            # Collect failed dies (pre/post value outside respective limits)
            post_ll = post_it.lower_limit if post_it else ll
            post_ul = post_it.upper_limit if post_it else ul
            pre_fail = (pre_val is not None and ((ll is not None and pre_val < ll) or (ul is not None and pre_val > ul)))
            post_fail = (post_val is not None and ((post_ll is not None and post_val < post_ll) or (post_ul is not None and post_val > post_ul)))
            if pre_fail or post_fail:
                fail_dies.append({
                    "die_id": row_idx,
                    "site": site_num,
                    "x_coord": x_c,
                    "y_coord": y_c,
                    "pre": round(pre_val, 6) if pre_val is not None else None,
                    "pre_code": pre_bit_val,
                    "post": round(post_val, 6) if post_val is not None else None,
                    "post_code": post_st,
                    "pre_fail": bool(pre_fail),
                    "post_fail": bool(post_fail),
                })

        # Target value
        target_value = None
        target_param_name = target_param
        if target_col and target_col in df.columns:
            t_vals = df[target_col].dropna()
            if len(t_vals) > 0:
                target_value = float(t_vals.iloc[0])
        elif target_param:
            tit = db.query(TestItem).filter(and_(TestItem.lot_id == lot_id, TestItem.item_name == target_param, TestItem.site == 0)).first()
            if tit:
                target_value = tit.lower_limit if tit.lower_limit is not None else tit.upper_limit

        return {
            "base_param": base_param,
            "step_mode": "actual",
            "pre_param_name": pre_param or pre_col,
            "pre_bit_param_name": pre_bit_param or pre_bit_col,
            "post_param_name": post_param or post_col,
            "post_bit_param_name": post_bit_param or post_bit_col,
            "unit": unit,
            "step_count": len(step_indices),
            "target_param_name": target_param_name,
            "target_value": target_value,
            "steps": steps_result,
            "sites": sites_list,
            "curves": curves,
            "fail_dies": fail_dies
        }

    # ── 2. Scan Step Mode (Sequentially scanned step parameters) ──
    # Determine step parameter names
    if param_names:
        step_param_list = [p.strip() for p in param_names.split(",") if p.strip()]
    else:
        # Discover steps from database TestItem for lot_id and site 0
        items = db.query(TestItem).filter(
            and_(TestItem.lot_id == lot_id, TestItem.site == 0)
        ).order_by(TestItem.item_number).all()
        step_param_list = []
        for it in items:
            name = it.item_name
            if name == base_param or (name.startswith(base_param) and (name[len(base_param):].isdigit() or name[len(base_param):] == '')):
                step_param_list.append(name)

    if not step_param_list:
        raise HTTPException(status_code=404, detail=f"No trim steps found for {base_param}")

    valid_step_cols = [c for c in step_param_list if c in available_cols]
    if not valid_step_cols:
        raise HTTPException(status_code=404, detail="None of the specified trim step parameters exist in data")

    cols_to_load = list(valid_step_cols)
    for extra in ['SITE_NUM', 'X_COORD', 'Y_COORD', 'SOFT_BIN']:
        if extra in available_cols and extra not in cols_to_load:
            cols_to_load.append(extra)

    try:
        df = pd.read_parquet(lot.parquet_path, columns=cols_to_load)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to read parquet data: {e}")

    # Deduplication for CP coordinate data
    if lot.data_type == 'CP' and 'X_COORD' in df.columns and 'Y_COORD' in df.columns:
        if data_range == 'final':
            df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')
        elif data_range == 'original':
            df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='first')

    # Filter PASS dies if requested
    if filter_type == 'pass' and 'SOFT_BIN' in df.columns:
        df = df[pd.to_numeric(df['SOFT_BIN'], errors='coerce').fillna(-1).astype(int).isin([1, 2])].copy()

    # Keep only scanned dies: exclude non-scanned dies whose scan steps (step >= 1) are all 0 or NaN
    if len(valid_step_cols) >= 2:
        scan_rest_cols = valid_step_cols[1:]
        rest_num = df[scan_rest_cols].apply(pd.to_numeric, errors='coerce')
        scanned_mask = (rest_num.notna() & (rest_num != 0)).any(axis=1)
        if scanned_mask.any():
            df = df[scanned_mask].copy()

    # Identify disabled or unscanned step columns (step >= 1 where all values are 0 or NaN)
    empty_step_cols = set()
    for step_idx, step_name in enumerate(valid_step_cols):
        if step_idx >= 1:
            col_num = pd.to_numeric(df[step_name], errors='coerce').dropna()
            if len(col_num) == 0 or (col_num == 0).all():
                empty_step_cols.add(step_name)

    # Query TestItem metadata
    test_items = db.query(TestItem).filter(
        and_(
            TestItem.lot_id == lot_id,
            TestItem.item_name.in_(valid_step_cols),
            TestItem.site == 0
        )
    ).all()
    item_map = {it.item_name: it for it in test_items}

    # Available sites
    sites_list = []
    if 'SITE_NUM' in df.columns:
        sites_list = sorted([int(s) for s in df['SITE_NUM'].unique() if pd.notna(s)])

    steps_result = []
    unit = item_map.get(valid_step_cols[0]).unit if (valid_step_cols and valid_step_cols[0] in item_map and item_map.get(valid_step_cols[0]).unit) else ""

    for step_idx, step_name in enumerate(valid_step_cols):
        it = item_map.get(step_name)
        ll = it.lower_limit if it else None
        ul = it.upper_limit if it else None
        step_unit = it.unit if it else ""
        item_number = it.item_number if it else step_idx + 1

        if filter_type == 'custom':
            if custom_ll is not None:
                ll = custom_ll
            if custom_ul is not None:
                ul = custom_ul

        if step_name in empty_step_cols:
            all_stats = calc_param_stats(np.array([], dtype=float), ll, ul, 0)
            stats_by_site = {}
            if 'SITE_NUM' in df.columns:
                for s in sites_list:
                    stats_by_site[s] = calc_param_stats(np.array([], dtype=float), ll, ul, 0)
        else:
            step_vals = df[step_name].dropna().values.astype(float)
            filtered_all = apply_filter(step_vals, filter_type, ll, ul, sigma, custom_min, custom_max)
            all_stats = calc_param_stats(filtered_all, ll, ul, len(filtered_all))

            # Per-site stats
            stats_by_site = {}
            if 'SITE_NUM' in df.columns:
                for s in sites_list:
                    s_df = df[df['SITE_NUM'] == s]
                    if step_name in s_df.columns:
                        s_vals = s_df[step_name].dropna().values.astype(float)
                        s_filtered = apply_filter(s_vals, filter_type, ll, ul, sigma, custom_min, custom_max)
                        s_stats = calc_param_stats(s_filtered, ll, ul, len(s_filtered))
                        stats_by_site[s] = s_stats
                    else:
                        stats_by_site[s] = None

        steps_result.append({
            "step_index": step_idx,
            "item_number": item_number,
            "param_name": step_name,
            "unit": step_unit,
            "lower_limit": ll,
            "upper_limit": ul,
            "stats_all": all_stats,
            "stats_by_site": stats_by_site
        })

    # Build per-die curves
    curves = []
    has_coords = ('X_COORD' in df.columns and 'Y_COORD' in df.columns)
    has_site = ('SITE_NUM' in df.columns)

    for row_idx, (df_idx, row) in enumerate(df.iterrows()):
        site_num = int(row['SITE_NUM']) if (has_site and pd.notna(row['SITE_NUM'])) else 1
        x_c = int(row['X_COORD']) if (has_coords and pd.notna(row['X_COORD'])) else None
        y_c = int(row['Y_COORD']) if (has_coords and pd.notna(row['Y_COORD'])) else None

        points = []
        for step_idx, step_name in enumerate(valid_step_cols):
            if step_name in empty_step_cols:
                points.append([step_idx, None])
            else:
                val = row[step_name]
                if pd.notna(val):
                    points.append([step_idx, round(float(val), 6)])
                else:
                    points.append([step_idx, None])

        curves.append({
            "die_id": row_idx,
            "site": site_num,
            "x_coord": x_c,
            "y_coord": y_c,
            "points": points
        })

    # Find matching target parameter if available
    target_value = None
    target_param_name = None
    base_clean = base_param.replace('_pre', '').replace('pre', '').replace('_PRE', '').replace('PRE', '')
    
    target_items = db.query(TestItem).filter(
        and_(
            TestItem.lot_id == lot_id,
            TestItem.site == 0,
            TestItem.item_name.ilike('%target%')
        )
    ).all()
    
    for tit in target_items:
        tname = tit.item_name
        if base_clean.lower() in tname.lower() or tname.lower().startswith(base_clean.lower()):
            target_param_name = tname
            target_value = tit.lower_limit if tit.lower_limit is not None else tit.upper_limit
            break

    return {
        "base_param": base_param,
        "step_mode": "scan",
        "unit": unit,
        "step_count": len(valid_step_cols),
        "target_param_name": target_param_name,
        "target_value": target_value,
        "steps": steps_result,
        "sites": sites_list,
        "curves": curves
    }


# ── 多LOT分析 API ─────────────────────────────────────────

@router.get("/multi/items")
def get_multi_lot_items(
    lot_ids: str = Query(..., description="逗号分隔的lot id，如 1,2,3"),
    filter_type: str = Query("all"),
    sigma: float = Query(3.0),
    data_range: str = Query("final"),
    db: Session = Depends(get_db),
):
    """
    多LOT参数汇总表：返回每个LOT的 site=0 参数统计
    """
    try:
        ids = [int(x) for x in lot_ids.split(",") if x.strip()]
        lots = db.query(Lot).filter(Lot.id.in_(ids)).all()
        lot_map = {l.id: l for l in lots}
        ordered_lots = [lot_map[i] for i in ids if i in lot_map]

        if not ordered_lots:
            return {"lots": [], "params": []}

        # 一次性获取所有相关的 TestItem 记录
        all_items = db.query(TestItem).filter(
            TestItem.lot_id.in_(ids),
            TestItem.site == 0
        ).all()

        from collections import defaultdict
        from app.services.stats import apply_filter, calc_param_stats

        # 如果需要过滤，则实时计算
        realtime_stats = defaultdict(dict)
        if filter_type != 'all':
            for lot in ordered_lots:
                if not lot.parquet_path or not os.path.exists(lot.parquet_path):
                    continue
                df = pd.read_parquet(lot.parquet_path)
                if lot.data_type == 'CP' and 'X_COORD' in df.columns and 'Y_COORD' in df.columns:
                    if data_range == 'final':
                        df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')
                    elif data_range == 'original':
                        df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='first')
                
                # Filter by PASS if requested
                if filter_type == 'pass' and 'SOFT_BIN' in df.columns:
                    df = df[pd.to_numeric(df['SOFT_BIN'], errors='coerce').fillna(-1).astype(int).isin([1, 2])].copy()
                
                lot_items = [it for it in all_items if it.lot_id == lot.id]
                for it in lot_items:
                    if it.item_name not in df.columns: continue
                    values = df[it.item_name].values.astype(float)
                    exec_qty = int(df[it.item_name].notna().sum())
                    
                    ll, ul = it.lower_limit, it.upper_limit
                    if filter_type == 'filter_by_sigma' and len(values[~np.isnan(values)]) > 1:
                        clean_vals = values[~np.isnan(values)]
                        m = np.mean(clean_vals)
                        s = np.std(clean_vals, ddof=1)
                        ll = float(m - sigma * s)
                        ul = float(m + sigma * s)
                    
                    filtered = apply_filter(values, filter_type, it.lower_limit, it.upper_limit, sigma)
                    realtime_stats[lot.id][it.item_name] = calc_param_stats(filtered, ll, ul, exec_qty)

        # 按 lot_id 和 item_name 组织数据
        item_data_map = defaultdict(dict)
        for it in all_items:
            if filter_type != 'all' and it.lot_id in realtime_stats and it.item_name in realtime_stats[it.lot_id]:
                item_data_map[it.item_name][it.lot_id] = realtime_stats[it.lot_id][it.item_name]
            else:
                item_data_map[it.item_name][it.lot_id] = {
                    "mean": it.mean,
                    "stdev": it.stdev,
                    "min_val": it.min_val,
                    "max_val": it.max_val,
                    "cpk": it.cpk,
                    "yield_rate": it.yield_rate,
                    "fail_count": it.fail_count,
                    "exec_qty": it.exec_qty,
                }

        # 以第一个LOT的参数顺序为基准
        ref_items = db.query(TestItem).filter(
            TestItem.lot_id == ordered_lots[0].id,
            TestItem.site == 0
        ).order_by(TestItem.item_number).all()

        # Load multi-lot comments if available
        saved_comments = {}
        sorted_ids = "_".join(sorted(x.strip() for x in lot_ids.split(",") if x.strip()))
        comments_filepath = os.path.join(ITEM_COMMENTS_DIR, f"multilot_{sorted_ids}.json")
        if os.path.exists(comments_filepath):
            try:
                with open(comments_filepath, "r", encoding="utf-8") as f:
                    saved_comments = json.load(f) or {}
            except Exception:
                saved_comments = {}

        params = []
        for ref in ref_items:
            row = {
                "item_number": ref.item_number,
                "item_name": ref.item_name,
                "unit": ref.unit,
                "lower_limit": ref.lower_limit,
                "upper_limit": ref.upper_limit,
                "comment": saved_comments.get(ref.item_name, "") if isinstance(saved_comments, dict) else "",
                "lots": {},
                "overall_stats": {}
            }
            
            lots_with_data = item_data_map.get(ref.item_name, {})
            
            for lot in ordered_lots:
                it_dict = lots_with_data.get(lot.id)
                if it_dict:
                    row["lots"][str(lot.id)] = it_dict

            # 计算 overall_stats
            lots_stats = [l for l in row["lots"].values() if l.get("exec_qty") and l.get("exec_qty") > 0]
            total_qty = sum(l["exec_qty"] for l in lots_stats)
            
            if total_qty > 0:
                # 均值合并
                sum_val = sum(l["mean"] * l["exec_qty"] for l in lots_stats if l.get("mean") is not None)
                overall_mean = sum_val / total_qty
                
                # 极值合并
                overall_min = min((l["min_val"] for l in lots_stats if l.get("min_val") is not None), default=None)
                overall_max = max((l["max_val"] for l in lots_stats if l.get("max_val") is not None), default=None)
                
                # Fail/Yield 合并
                overall_fail = sum(l["fail_count"] for l in lots_stats if l.get("fail_count") is not None)
                overall_yield = 1 - (overall_fail / total_qty)
                
                # CPK 简化计算 (仅基于合并均值)
                overall_cpk = None
                overall_stdev = None
                if ref.lower_limit is not None or ref.upper_limit is not None:
                    overall_cpk = min((l["cpk"] for l in lots_stats if l.get("cpk") is not None), default=None)
                
                # Stdev 合并 (方差加权平均)
                try:
                    sum_sq = sum(l["exec_qty"] * ((l.get("stdev") or 0)**2 + (l.get("mean") or 0)**2) 
                                 for l in lots_stats if l.get("mean") is not None)
                    overall_var = (sum_sq / total_qty) - overall_mean**2
                    overall_stdev = math.sqrt(max(0, overall_var))
                except:
                    overall_stdev = None

                row["overall_stats"] = {
                    "mean": overall_mean,
                    "stdev": overall_stdev,
                    "exec_qty": total_qty,
                    "min_val": overall_min,
                    "max_val": overall_max,
                    "fail_count": overall_fail,
                    "yield_rate": overall_yield,
                    "cpk": overall_cpk
                }

            params.append(row)

        return {
            "lots": [{"id": l.id, "filename": l.filename, "lot_id": l.lot_id, "wafer_id": l.wafer_id, "product_name": l.product_name} for l in ordered_lots],
            "params": params,
        }
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/multi/trim_step_data")
def get_multi_trim_step_data(
    lot_ids: str = Query(..., description="逗号分隔的lot id，如 1,2,3"),
    pre_param: Optional[str] = Query(None),
    pre_bit_param: Optional[str] = Query(None),
    post_param: Optional[str] = Query(None),
    post_bit_param: Optional[str] = Query(None),
    target_param: Optional[str] = Query(None),
    filter_type: str = Query("all"),
    sigma: float = Query(3.0),
    data_range: str = Query("final"),
    custom_min: Optional[float] = Query(None),
    custom_max: Optional[float] = Query(None),
    custom_ll: Optional[float] = Query(None),
    custom_ul: Optional[float] = Query(None),
    db: Session = Depends(get_db),
):
    """
    多LOT Trim Step 统计（仅 Actual 模式：pre/post/bit 聚合）。
    返回每个 LOT 的 step 统计，不包含 per-die curves / 失效明细。
    """
    try:
        ids = [int(x) for x in lot_ids.split(",") if x.strip()]
        lots = db.query(Lot).filter(Lot.id.in_(ids)).all()
        lot_map = {l.id: l for l in lots}
        ordered_lots = [lot_map[i] for i in ids if i in lot_map]
        if not ordered_lots:
            raise HTTPException(status_code=404, detail="No lots found")

        import pyarrow.parquet as pq
        from app.services.stats import apply_filter, calc_param_stats

        def _calc_trim_steps(df, pre_col, post_col, post_bit_col, step_indices, ll, ul, unit, param_label):
            steps_result = []
            for st in step_indices:
                if st == 0:
                    step_vals = df[pre_col].dropna().values.astype(float)
                    filtered_all = apply_filter(step_vals, filter_type, ll, ul, sigma, custom_min, custom_max)
                    stats_all = calc_param_stats(filtered_all, ll, ul, len(filtered_all))
                    pre_mean = stats_all.get("mean")
                    post_mean = None
                    all_mean = 0.0
                else:
                    mask = (df[post_bit_col] == st) if post_bit_col else pd.Series(True, index=df.index)
                    st_df = df[mask]
                    pre_step_vals = st_df[pre_col].dropna().values.astype(float) if pre_col else np.array([])
                    pre_stats = calc_param_stats(apply_filter(pre_step_vals, filter_type, ll, ul, sigma, custom_min, custom_max), ll, ul, len(pre_step_vals))
                    post_step_vals = st_df[post_col].dropna().values.astype(float) if (post_col and post_col in st_df.columns) else np.array([])
                    post_stats = calc_param_stats(apply_filter(post_step_vals, filter_type, ll, ul, sigma, custom_min, custom_max), ll, ul, len(post_step_vals))
                    stats_all = post_stats
                    pre_mean = pre_stats.get("mean")
                    post_mean = post_stats.get("mean")
                    all_mean = round(post_mean - pre_mean, 6) if (post_mean is not None and pre_mean is not None) else None

                stats_all["pre_mean"] = pre_mean
                stats_all["post_mean"] = post_mean
                stats_all["all_mean"] = all_mean

                steps_result.append({
                    "step_index": st,
                    "param_name": pre_col if st == 0 else f"{param_label or pre_col} (Step {st})",
                    "unit": unit,
                    "lower_limit": ll,
                    "upper_limit": ul,
                    "pre_mean": pre_mean,
                    "post_mean": post_mean,
                    "all_mean": all_mean,
                    "delta_mean": all_mean,
                    "pre_min": (pre_stats if st > 0 else stats_all).get("min_val"),
                    "pre_max": (pre_stats if st > 0 else stats_all).get("max_val"),
                    "exec_qty": stats_all.get("exec_qty"),
                    "stats_all": stats_all,
                })
            return steps_result

        def _calc_trim_curves(df, pre_col, post_col, post_bit_col, step_indices, lot_id=None):
            curves = []
            has_coords = ('X_COORD' in df.columns and 'Y_COORD' in df.columns)
            has_site = ('SITE_NUM' in df.columns)
            for row_idx, (df_idx, row) in enumerate(df.iterrows()):
                site_num = int(row['SITE_NUM']) if (has_site and pd.notna(row['SITE_NUM'])) else 1
                x_c = int(row['X_COORD']) if (has_coords and pd.notna(row['X_COORD'])) else None
                y_c = int(row['Y_COORD']) if (has_coords and pd.notna(row['Y_COORD'])) else None
                points = []
                pre_val = float(row[pre_col]) if (pre_col and pd.notna(row[pre_col])) else None
                points.append([0, 0.0 if pre_val is not None else None])
                post_st = int(row[post_bit_col]) if (post_bit_col and pd.notna(row[post_bit_col])) else None
                post_val = float(row[post_col]) if (post_col and pd.notna(row[post_col])) else None
                for st in step_indices:
                    if st == 0:
                        continue
                    if post_st == st and post_val is not None and pre_val is not None:
                        points.append([st, round(post_val - pre_val, 6)])
                    else:
                        points.append([st, None])
                curves.append({
                    "die_id": f"{lot_id}_{row_idx}" if lot_id is not None else row_idx,
                    "lot_id": lot_id,
                    "site": site_num,
                    "x_coord": x_c,
                    "y_coord": y_c,
                    "points": points,
                })
            return curves

        result_lots = []
        lot_dfs = []  # (lot_id, display_name, df, pre_col, post_col, post_bit_col, unit, ll, ul, target_value)

        for lot in ordered_lots:
            if not lot.parquet_path or not os.path.exists(lot.parquet_path):
                continue
            try:
                parquet_file = pq.ParquetFile(lot.parquet_path)
                available_cols = set(parquet_file.schema.names)
            except Exception:
                continue

            pre_col = pre_param if pre_param in available_cols else None
            pre_bit_col = pre_bit_param if pre_bit_param in available_cols else None
            post_col = post_param if post_param in available_cols else None
            post_bit_col = post_bit_param if post_bit_param in available_cols else None
            target_col = target_param if target_param in available_cols else None
            if not pre_col:
                continue

            cols_to_load = [c for c in [pre_col, pre_bit_col, post_col, post_bit_col, target_col] if c]
            for extra in ['SITE_NUM', 'X_COORD', 'Y_COORD', 'SOFT_BIN']:
                if extra in available_cols and extra not in cols_to_load:
                    cols_to_load.append(extra)

            try:
                df = pd.read_parquet(lot.parquet_path, columns=cols_to_load)
            except Exception:
                continue

            if lot.data_type == 'CP' and 'X_COORD' in df.columns and 'Y_COORD' in df.columns:
                if data_range == 'final':
                    df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')
                elif data_range == 'original':
                    df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='first')

            if filter_type == 'pass' and 'SOFT_BIN' in df.columns:
                df = df[pd.to_numeric(df['SOFT_BIN'], errors='coerce').fillna(-1).astype(int).isin([1, 2])].copy()

            # Per-lot limits
            test_items = db.query(TestItem).filter(
                and_(
                    TestItem.lot_id == lot.id,
                    TestItem.site == 0,
                    TestItem.item_name.in_([c for c in [pre_param, post_param] if c]),
                )
            ).all()
            item_map = {it.item_name: it for it in test_items}
            pre_it = item_map.get(pre_param)
            post_it = item_map.get(post_param)

            unit = (pre_it.unit if pre_it and pre_it.unit else "") or (post_it.unit if post_it and post_it.unit else "")
            ll = pre_it.lower_limit if pre_it else (post_it.lower_limit if post_it else None)
            ul = pre_it.upper_limit if pre_it else (post_it.upper_limit if post_it else None)
            if filter_type == 'custom':
                if custom_ll is not None:
                    ll = custom_ll
                if custom_ul is not None:
                    ul = custom_ul

            post_steps = []
            if post_bit_col and post_bit_col in df.columns:
                post_steps = sorted([int(x) for x in df[post_bit_col].dropna().unique()])
            elif post_col:
                post_steps = [1]
            step_indices = sorted(list(set([0] + post_steps)))

            steps_result = _calc_trim_steps(df, pre_col, post_col, post_bit_col, step_indices, ll, ul, unit, post_param)
            curves = _calc_trim_curves(df, pre_col, post_col, post_bit_col, step_indices, lot_id=lot.id)

            sites_list = []
            if 'SITE_NUM' in df.columns:
                sites_list = sorted([int(s) for s in df['SITE_NUM'].unique() if pd.notna(s)])

            target_value = None
            target_param_name = target_param
            if target_col and target_col in df.columns:
                t_vals = df[target_col].dropna()
                if len(t_vals) > 0:
                    target_value = float(t_vals.iloc[0])
            elif target_param:
                tit = db.query(TestItem).filter(and_(TestItem.lot_id == lot.id, TestItem.item_name == target_param, TestItem.site == 0)).first()
                if tit:
                    target_value = tit.lower_limit if tit.lower_limit is not None else tit.upper_limit

            result_lots.append({
                "lot_id": lot.id,
                "display_name": lot.wafer_id or lot.lot_id or lot.filename,
                "unit": unit,
                "target_param_name": target_param_name,
                "target_value": target_value,
                "sites": sites_list,
                "steps": steps_result,
                "curves": curves,
            })
            lot_dfs.append((lot.id, lot.wafer_id or lot.lot_id or lot.filename, df, pre_col, post_col, post_bit_col, unit, ll, ul, target_value))

        # ALL 聚合：合并所有 LOT 的 die
        all_steps = []
        all_curves = []
        all_unit = ""
        all_target = None
        if lot_dfs:
            first = lot_dfs[0]
            all_unit = first[6]
            all_target = first[9]
            merged = pd.concat([d[2] for d in lot_dfs], ignore_index=True)
            all_ll, all_ul = first[7], first[8]
            all_post_steps = []
            for d in lot_dfs:
                pbc = d[5]
                if pbc and pbc in merged.columns:
                    all_post_steps += [int(x) for x in merged[pbc].dropna().unique()]
            all_step_indices = sorted(list(set([0] + all_post_steps)))
            all_steps = _calc_trim_steps(merged, first[3], first[4], first[5], all_step_indices, all_ll, all_ul, all_unit, post_param)
            for d in lot_dfs:
                all_curves += _calc_trim_curves(d[2], d[3], d[4], d[5], all_step_indices, lot_id=d[0])

        return {
            "unit": all_unit,
            "lower_limit": all_ll,
            "upper_limit": all_ul,
            "target_param_name": target_param,
            "target_value": all_target,
            "pre_param_name": pre_param,
            "pre_bit_param_name": pre_bit_param,
            "post_param_name": post_param,
            "post_bit_param_name": post_bit_param,
            "lots": result_lots,
            "all_steps": all_steps,
            "all_curves": all_curves,
        }
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/multi/export_items/start")
def start_multi_export_test_items(
    lot_ids: str = Query(...),
    filter_type: str = Query("all"),
    sigma: float = Query(3.0),
    data_range: str = Query("final"),
    chars_row: int = Query(3),
    selected_items: str = Query(""),
    single_lot_name: str = Query("all_lot"),
    mode: str = Query("single"),
    delta_site: float = Query(3.0),
    background_tasks: BackgroundTasks = None,
    db: Session = Depends(get_db),
):
    """启动多LOT异步导出任务"""
    task_id = str(uuid.uuid4())
    export_tasks[task_id] = {
        "status": "processing",
        "progress": 0,
        "result": None,
        "filename": f"MultiLOT_Report_{filter_type}.xlsx",
        "created_at": time.time()
    }
    
    background_tasks.add_task(
        run_multi_export_task,
        task_id, lot_ids, filter_type, sigma, data_range, chars_row, selected_items, single_lot_name, mode, delta_site, db
    )
    
    return {"task_id": task_id}

def run_multi_export_task(
    task_id: str,
    lot_ids: str,
    filter_type: str,
    sigma: float,
    data_range: str,
    chars_row: int,
    selected_items: str,
    single_lot_name: str,
    mode: str,
    delta_site: float,
    db: Session
):
    """后台执行多LOT导出任务"""
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        import xlsxwriter
        import pandas as pd
        import io
        import numpy as np
        import os

        export_tasks[task_id]["progress"] = 5
        
        ids = [int(x) for x in lot_ids.split(",") if x.strip()]
        lots = db.query(Lot).filter(Lot.id.in_(ids)).all()
        lot_map = {l.id: l for l in lots}
        ordered_lots = [lot_map[i] for i in ids if i in lot_map]
        if not ordered_lots:
            export_tasks[task_id].update({"status": "failed", "error": "LOT不存在"})
            return
        export_mode = 'lot' if str(mode).lower() == 'lot' else 'single'

        # 1. 获取汇总数据 (使用已有的 multi/items 逻辑)
        multi_data = get_multi_lot_items(lot_ids, filter_type, sigma, data_range, db)
        items_summary = multi_data['params']
        
        if selected_items:
            try:
                sel_nums = [int(x.strip()) for x in selected_items.split(',') if x.strip()]
                if sel_nums:
                    items_summary = [it for it in items_summary if it['item_number'] in sel_nums]
            except ValueError:
                pass

        export_tasks[task_id]["progress"] = 15

        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            workbook = writer.book
            
            # ─── Sheet 1: Stats & Info ───
            stats_sheet = workbook.add_worksheet('Stats')
            
            # 定义格式
            info_label_fmt = workbook.add_format({'bold': True, 'border': 1, 'bg_color': '#F2F2F2', 'align': 'left'})
            info_val_fmt = workbook.add_format({'border': 1, 'align': 'left'})
            header_fmt = workbook.add_format({'bold': True, 'bg_color': '#D9D9D9', 'border': 1, 'align': 'center'})
            cell_fmt = workbook.add_format({'border': 1, 'align': 'center'})
            LOT_COLORS = ['#4dabf7', '#ff6b6b', '#69db7c', '#ffd43b', '#e599f7', '#ffa94d', '#74c0fc', '#a9e34b']
            
            # 多LOT汇总信息
            total_die = sum(l.die_count or 0 for l in ordered_lots)
            total_pass = sum(l.pass_count or 0 for l in ordered_lots)
            avg_yield = total_pass / total_die if total_die > 0 else 0
            
            display_name = f"{single_lot_name} ({len(ordered_lots)} LOTs)"
            
            info_data = [
                ("名称", display_name),
                ("LOT数量", str(len(ordered_lots))),
                ("测试数量", str(total_die)),
                ("PASS数量", str(total_pass)),
                ("平均良率", f"{avg_yield*100:.2f}%"),
                ("导出时间", pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S'))
            ]
            
            for row_idx, (label, val) in enumerate(info_data):
                stats_sheet.write(row_idx, 0, label, info_label_fmt)
                stats_sheet.write(row_idx, 1, val, info_val_fmt)
            
            row = len(info_data) + 2
            
            # 整理统计数据
            df_stats_list = []
            for it in items_summary:
                s = it.get('overall_stats', {})
                row_data = {
                    'item_number': it['item_number'],
                    'item_name': it['item_name'],
                    'unit': it['unit'],
                    'lower_limit': it['lower_limit'],
                    'upper_limit': it['upper_limit'],
                    'min_val': s.get('min_val'),
                    'max_val': s.get('max_val'),
                    'exec_qty': s.get('exec_qty'),
                    'fail_count': s.get('fail_count'),
                    'fail_rate': (s.get('fail_count') / s.get('exec_qty')) if s.get('exec_qty') else 0,
                    'yield_rate': s.get('yield_rate'),
                    'mean': s.get('mean'),
                    'stdev': s.get('stdev'),
                    'cpk': s.get('cpk'),
                    'comment': it.get('comment', '')
                }
                if export_mode == 'lot':
                    lot_stats = it.get('lots', {})
                    lot_mean_values = []
                    for lot in ordered_lots:
                        stats = lot_stats.get(str(lot.id), {})
                        row_data[f'lot_{lot.id}_mean'] = stats.get('mean')
                        row_data[f'lot_{lot.id}_stdev'] = stats.get('stdev')
                        if stats.get('mean') is not None and not pd.isna(stats.get('mean')):
                            lot_mean_values.append(stats.get('mean'))
                    if len(lot_mean_values) >= 2:
                        mean_delta = max(lot_mean_values) - min(lot_mean_values)
                        row_data['mean_delta'] = mean_delta
                        row_data['mean_pct'] = (mean_delta / s.get('mean')) if s.get('mean') else None
                        threshold = abs(s.get('mean') * (delta_site / 100)) if s.get('mean') is not None else None
                        row_data['mean_delta_alert'] = threshold is not None and mean_delta > threshold
                df_stats_list.append(row_data)
            
            df_stats = pd.DataFrame(df_stats_list)
            if not df_stats.empty:
                column_mapping = {
                    'item_number': '#', 'item_name': 'TestItem', 'lower_limit': 'L.Limit',
                    'upper_limit': 'U.Limit', 'unit': 'Units', 'min_val': 'Min',
                    'max_val': 'Max', 'exec_qty': 'Exec Qty', 'fail_count': 'Failures',
                    'fail_rate': 'Fail Rate', 'yield_rate': 'Yield'
                }
                if export_mode == 'lot':
                    for idx, lot in enumerate(ordered_lots, start=1):
                        if lot.lot_id and lot.wafer_id:
                            lot_name = f"{lot.lot_id}-{lot.wafer_id}"
                        else:
                            lot_name = lot.wafer_id or lot.lot_id or lot.filename or f"LOT {idx}"
                        column_mapping[f'lot_{lot.id}_mean'] = f'{lot_name} Mean'
                        column_mapping[f'lot_{lot.id}_stdev'] = f'{lot_name} Stdev'
                    column_mapping['mean_delta'] = 'Mean Delta'
                    column_mapping['mean_pct'] = 'Mean_%'
                else:
                    column_mapping['mean'] = 'Mean'
                    column_mapping['stdev'] = 'Stdev'
                column_mapping['cpk'] = 'CPK'
                if 'comment' in df_stats.columns:
                    column_mapping['comment'] = 'Comment'
                existing_cols = [c for c in column_mapping.keys() if c in df_stats.columns]
                mean_delta_alerts = df_stats['mean_delta_alert'] if 'mean_delta_alert' in df_stats.columns else None
                lot_color_by_col_index = {}
                if export_mode == 'lot':
                    lot_index_by_id = {lot.id: idx for idx, lot in enumerate(ordered_lots)}
                    for c_idx, source_col in enumerate(existing_cols):
                        if source_col.startswith('lot_') and (source_col.endswith('_mean') or source_col.endswith('_stdev')):
                            try:
                                lot_id = int(source_col.split('_')[1])
                                lot_idx = lot_index_by_id.get(lot_id)
                                if lot_idx is not None:
                                    lot_color_by_col_index[c_idx] = LOT_COLORS[lot_idx % len(LOT_COLORS)]
                            except (ValueError, IndexError):
                                pass
                df_stats = df_stats[existing_cols].rename(columns=column_mapping)
                
                # 写入参数统计表
                start_stats_row = row
                num_rows = len(df_stats)
                num_cols = len(df_stats.columns)
                
                for r_idx in range(num_rows + 1):
                    for c_idx in range(num_cols):
                        is_header = (r_idx == 0)
                        col_name = df_stats.columns[c_idx]
                        fmt_props = {'border': 1, 'valign': 'vcenter'}
                        
                        if r_idx == 0: fmt_props['top'] = 2
                        if r_idx == num_rows: fmt_props['bottom'] = 2
                        if c_idx == 0: fmt_props['left'] = 2
                        if c_idx == num_cols - 1: fmt_props['right'] = 2
                        
                        if is_header:
                            fmt_props.update({'bold': True, 'align': 'center', 'bg_color': '#D9D9D9'})
                            val = col_name
                            if c_idx in lot_color_by_col_index:
                                fmt_props.update({'font_color': lot_color_by_col_index[c_idx]})
                        else:
                            fmt_props['align'] = 'left' if col_name in ['TestItem', 'Comment'] else 'center'
                            val = df_stats.iloc[r_idx - 1, c_idx]
                            if pd.isna(val): val = ""
                            if col_name in ['Fail Rate', 'Yield', 'Mean_%'] and isinstance(val, (int, float)):
                                fmt_props['num_format'] = '0.00%'
                            if col_name == 'CPK' and isinstance(val, (int, float)):
                                if val < 1.0: fmt_props.update({'font_color': 'red', 'bold': True})
                                elif val < 1.33: fmt_props.update({'font_color': '#FF8C00'})
                            if col_name == 'Mean Delta' and isinstance(val, (int, float)):
                                if mean_delta_alerts is not None and bool(mean_delta_alerts.iloc[r_idx - 1]):
                                    fmt_props.update({'font_color': 'red', 'bold': True})
                            if c_idx in lot_color_by_col_index:
                                fmt_props.update({'font_color': lot_color_by_col_index[c_idx], 'bold': True})
                        
                        cell_fmt = workbook.add_format(fmt_props)
                        stats_sheet.write(start_stats_row + r_idx, c_idx, val, cell_fmt)
                
                # 设置列宽
                for c_idx in range(num_cols):
                    col_name = df_stats.columns[c_idx]
                    if col_name == '#': stats_sheet.set_column(c_idx, c_idx, 8)
                    elif col_name == 'TestItem': stats_sheet.set_column(c_idx, c_idx, 40)
                    elif col_name == 'Comment': stats_sheet.set_column(c_idx, c_idx, 25)
                    else: stats_sheet.set_column(c_idx, c_idx, 12)

            export_tasks[task_id]["progress"] = 30

            # ─── Sheet 2: Histograms ───
            hist_sheet = workbook.add_worksheet('Histograms')
            hist_sheet.set_column(0, 0, 10)
            hist_sheet.set_column(1, 1, 30)
            hist_sheet.set_column(2, 50, 10)
            
            header_format = workbook.add_format({'bold': True, 'font_color': 'blue'})
            hist_sheet.write(0, 2, "Data:", header_format)
            hist_sheet.write(0, 3, display_name, header_format)
            
            from app.services.stats import calc_hist_x_range
            
            def draw_stats_line(ax_obj, y_pos, items_groups):
                # items_groups 为 list of list, 每一项绘制一行
                for idx, group in enumerate(items_groups):
                    line_text = "   ".join([f"{k}{v}" for k, v in group])
                    # y 轴位置向下偏移
                    current_y = y_pos - (idx * 0.05)
                    ax_obj.text(0.5, current_y, line_text, transform=ax_obj.transAxes, 
                                color='#000000', fontweight='bold', fontsize=8, ha='center')

            _plot_lock.acquire()
            try:
                fig, ax = plt.subplots(figsize=(5.47, 4.5)) 
            except Exception:
                _plot_lock.release()
                raise
            LOT_COLORS = ['#4dabf7', '#ff6b6b', '#69db7c', '#ffd43b', '#e599f7', '#ffa94d', '#74c0fc', '#a9e34b']
            
            total_items = len(items_summary)
            for i, item in enumerate(items_summary):
                # 进度: 30% -> 80%
                current_progress = 30 + int((i / total_items) * 50) if total_items > 0 else 30
                export_tasks[task_id]["progress"] = current_progress

                p_name = item['item_name']
                p_num = item['item_number']
                
                # 获取多LOT直方图数据
                hist_data = get_multi_lot_param_hist(lot_ids, p_name, filter_type, sigma, data_range, db=db)
                
                ll, ul = hist_data['lower_limit'], hist_data['upper_limit']
                unit = hist_data['unit'] or ''
                edges = np.array(hist_data['global_edges'])
                
                ax.clear()
                ax.set_axisbelow(True)
                ax.yaxis.grid(True, linestyle='--', alpha=0.5, zorder=0)
                
                overall_counts = np.zeros(len(edges) - 1)
                for lot_hist in hist_data['lots']:
                    overall_counts += np.array(lot_hist['counts'])

                exceeds_limit = hist_data.get('exceeds_limit', False)
                ll_bin_idx = hist_data.get('ll_bin_index')
                ul_bin_idx = hist_data.get('ul_bin_index')
                o_stats = hist_data.get('overall_stats', {})

                if exceeds_limit:
                    # 如果超出范围，使用不均匀轴 (按索引绘图)
                    bar_w = 0.9
                    if export_mode == 'lot':
                        for lot_idx, lot_hist in enumerate(hist_data['lots']):
                            lot_label = lot_hist.get('wafer_id') or lot_hist.get('lot_id_str') or lot_hist.get('filename') or f"LOT {lot_idx + 1}"
                            ax.bar(
                                range(len(overall_counts)),
                                np.array(lot_hist['counts']),
                                width=bar_w,
                                alpha=0.55,
                                color=LOT_COLORS[lot_idx % len(LOT_COLORS)],
                                label=lot_label,
                                zorder=3
                            )
                    else:
                        ax.bar(range(len(overall_counts)), overall_counts, width=bar_w, alpha=0.7, color='#4dabf7', label=display_name, zorder=3)
                    
                    if ll_bin_idx is not None:
                        ax.axvline(ll_bin_idx, color='red', linestyle='--', linewidth=1.5, zorder=4)
                        ax.text(ll_bin_idx, ax.get_ylim()[1]*0.5, f'LL:{ll}', color='red', fontsize=7, ha='left', va='center', rotation=0)
                    if ul_bin_idx is not None:
                        ax.axvline(ul_bin_idx, color='red', linestyle='--', linewidth=1.5, zorder=4)
                        ax.text(ul_bin_idx, ax.get_ylim()[1]*0.5, f'UL:{ul}', color='red', fontsize=7, ha='right', va='center', rotation=0)
                    
                    tick_indices = np.linspace(0, len(edges)-2, 11).astype(int)
                    ax.set_xticks(tick_indices)
                    ax.set_xticklabels([f"{edges[t]:.3f}" for t in tick_indices], rotation=30)
                else:
                    # 均匀分布 (按实际值绘图)
                    bin_centers = (edges[:-1] + edges[1:]) / 2
                    bin_w = edges[1] - edges[0] if len(edges) > 1 else 1
                    
                    if o_stats.get('min_val') is not None:
                        data_min, data_max = float(o_stats['min_val']), float(o_stats['max_val'])
                        edges_min, edges_max = float(edges[0]), float(edges[-1])
                        x_range_info = calc_hist_x_range(data_min, data_max, ll, ul, edges_min, edges_max)
                        x_min, x_max = x_range_info['x_min'], x_range_info['x_max']
                        
                        # 确保柱子在极窄情况下依然可见 (参考 AnalysisView 逻辑)
                        bar_w = max(bin_w * 0.9, (x_max - x_min) * 0.015)
                        
                        # 处理最小高度 (可选，但建议加上以保持一致性)
                        max_count = np.max(overall_counts) if len(overall_counts) > 0 else 1
                        min_h = max_count * 0.02
                        final_counts = [max(c, min_h) if 0 < c < max_count * 0.02 else c for c in overall_counts]

                        if export_mode == 'lot':
                            for lot_idx, lot_hist in enumerate(hist_data['lots']):
                                lot_label = lot_hist.get('wafer_id') or lot_hist.get('lot_id_str') or lot_hist.get('filename') or f"LOT {lot_idx + 1}"
                                lot_counts = np.array(lot_hist['counts'])
                                lot_final_counts = [max(c, min_h) if 0 < c < max_count * 0.02 else c for c in lot_counts]
                                ax.bar(
                                    bin_centers,
                                    lot_final_counts,
                                    width=bar_w,
                                    alpha=0.55,
                                    color=LOT_COLORS[lot_idx % len(LOT_COLORS)],
                                    label=lot_label,
                                    zorder=3
                                )
                        else:
                            ax.bar(bin_centers, final_counts, width=bar_w, alpha=0.7, color='#4dabf7', label=display_name, zorder=3)
                        
                        if ll is not None:
                            ax.axvline(ll, color='red', linestyle='--', linewidth=1.5, zorder=4)
                            ax.text(ll, ax.get_ylim()[1]*0.5, f'LL:{ll}', color='red', fontsize=7, ha='left', va='center', rotation=0)
                        if ul is not None:
                            ax.axvline(ul, color='red', linestyle='--', linewidth=1.5, zorder=4)
                            ax.text(ul, ax.get_ylim()[1]*0.5, f'UL:{ul}', color='red', fontsize=7, ha='right', va='center', rotation=0)
                        
                        ax.set_xlim(x_min, x_max)
                        ax.set_xticks(x_range_info['ticks'])
                        ax.xaxis.set_major_formatter(plt.FormatStrFormatter('%.3f'))
                        ax.tick_params(axis='x', rotation=30)

                ax.set_title(f"{p_num}.{p_name}", fontsize=12, fontweight='bold', color='black', pad=32)
                cpk_val = o_stats.get('cpk', 0) or 0
                stats_info_groups = [
                    [
                        ("Min=", f"{o_stats.get('min_val', 0):.4f}"), 
                        ("Max=", f"{o_stats.get('max_val', 0):.4f}")
                    ],
                    [
                        ("Mean=", f"{o_stats.get('mean', 0):.4f}"),
                        ("Stdev=", f"{o_stats.get('stdev', 0):.4f}" if o_stats.get('stdev') is not None else "0.0000"),
                        ("CPK=", f"{cpk_val:.4f}")
                    ]
                ]
                draw_stats_line(ax, 1.08, stats_info_groups)
                ax.set_ylabel("Parts", fontsize=8)
                ax.set_xlabel(unit, fontsize=12, fontweight='bold', color='black')
                ax.tick_params(labelsize=7)
                
                # 添加 Legend 显示汇总 LOT 信息
                ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.22), ncol=4, fontsize=7, frameon=False)
                
                fig.tight_layout()
                img_data = io.BytesIO()
                plt.savefig(img_data, format='png', dpi=100, bbox_inches='tight')
                img_data.seek(0)
                
                group_idx = i // chars_row
                within_group_idx = i % chars_row
                r_idx = group_idx * 22 + 2
                c_idx = within_group_idx * 7 + 2
                info_r_idx = group_idx * 22 + 6 + within_group_idx
                hist_sheet.write(info_r_idx, 0, p_num)
                hist_sheet.write(info_r_idx, 1, p_name)
                hist_sheet.insert_image(r_idx, c_idx, f'h_{i}.png', {'image_data': img_data, 'x_scale': 1.0, 'y_scale': 1.0})

            plt.close(fig)
            _plot_lock.release()
            export_tasks[task_id]["progress"] = 80

            # ─── Sheet 3: Bin Info ───
            bin_sheet = workbook.add_worksheet('BinInfo')
            
            multi_bin_data = get_multi_lot_bin_summary(lot_ids, data_range, db)
            combined_bins = []
            total_all_lots = 0
            for b in multi_bin_data['bins']:
                count = sum(l['count'] for l in b['lots'].values())
                total_all_lots += count
                combined_bins.append({
                    'bin_number': b['bin_number'],
                    'bin_name': b['bin_name'],
                    'count': count
                })
            for b in combined_bins:
                b['pct'] = b['count'] / total_all_lots if total_all_lots > 0 else 0

            headers = ['Bin', 'Name', 'Total Count', '% of total']
            for c, h in enumerate(headers):
                bin_sheet.write(0, c, h, header_fmt)
            
            # 设置列宽
            bin_sheet.set_column(0, 3, 12)
            bin_sheet.set_column(1, 1, 25)
            
            # 统一样式：黑色字体
            black_cell_fmt = workbook.add_format({'border': 1, 'align': 'center', 'font_color': 'black'})
            black_left_fmt = workbook.add_format({'border': 1, 'align': 'left', 'font_color': 'black'})
            black_pct_fmt = workbook.add_format({'border': 1, 'align': 'center', 'font_color': 'black', 'num_format': '0.00%'})
            
            row = 1
            for b in combined_bins:
                bin_sheet.write(row, 0, b['bin_number'], black_cell_fmt)
                bin_sheet.write(row, 1, b['bin_name'], black_left_fmt)
                bin_sheet.write(row, 2, b['count'], black_cell_fmt)
                bin_sheet.write(row, 3, b['pct'], black_pct_fmt)
                row += 1

            export_tasks[task_id]["progress"] = 95


            export_tasks[task_id]["progress"] = 95

        output.seek(0)
        export_tasks[task_id].update({
            "status": "completed",
            "progress": 100,
            "result": output
        })
    except Exception as e:
        import traceback
        traceback.print_exc()
        export_tasks[task_id].update({"status": "failed", "error": str(e)})



@router.get("/multi/param_hist")
def get_multi_lot_param_hist(
    lot_ids: str = Query(...),
    param_name: str = Query(...),
    filter_type: str = Query("all"),
    sigma: float = Query(3.0),
    data_range: str = Query("final"),
    custom_min: Optional[float] = Query(None),
    custom_max: Optional[float] = Query(None),
    custom_ll: Optional[float] = Query(None),
    custom_ul: Optional[float] = Query(None),
    db: Session = Depends(get_db),
):
    """
    多LOT单参数直方图数据，各LOT共用同一套 global_edges
    """
    from app.services.stats import apply_filter, calc_param_stats, calc_hist_edges

    ids = [int(x) for x in lot_ids.split(",") if x.strip()]
    lots = db.query(Lot).filter(Lot.id.in_(ids)).all()
    lot_map = {l.id: l for l in lots}
    ordered_lots = [lot_map[i] for i in ids if i in lot_map]

    # 获取 limit/unit（从第一个LOT）
    ref_item = db.query(TestItem).filter(
        TestItem.lot_id == ordered_lots[0].id,
        TestItem.item_name == param_name,
        TestItem.site == 0
    ).first()
    ll = ref_item.lower_limit if ref_item else None
    ul = ref_item.upper_limit if ref_item else None
    unit = ref_item.unit if ref_item else ""

    if filter_type == 'custom':
        if custom_ll is not None:
            ll = custom_ll
        if custom_ul is not None:
            ul = custom_ul

    # 先收集所有LOT的全部数据，计算全局 edges
    all_raw_combined = []
    lot_raw_values: dict = {}
    for lot in ordered_lots:
        if not lot.parquet_path or not os.path.exists(lot.parquet_path):
            lot_raw_values[lot.id] = np.array([])
            continue
        df = pd.read_parquet(lot.parquet_path)
        if param_name not in df.columns:
            lot_raw_values[lot.id] = np.array([])
            continue
        if lot.data_type == 'CP' and 'X_COORD' in df.columns and 'Y_COORD' in df.columns:
            if data_range == 'final':
                df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')
            elif data_range == 'original':
                df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='first')
        
        # Filter by PASS if requested
        if filter_type == 'pass' and 'SOFT_BIN' in df.columns:
            df = df[pd.to_numeric(df['SOFT_BIN'], errors='coerce').fillna(-1).astype(int).isin([1, 2])].copy()

        vals = df[param_name].dropna().values.astype(float)
        lot_raw_values[lot.id] = vals
        all_raw_combined.extend(vals.tolist())

    all_raw_arr = np.array(all_raw_combined)

    if filter_type == 'filter_by_sigma' and len(all_raw_arr) > 1:
        mean_val = np.mean(all_raw_arr)
        std_val = np.std(all_raw_arr, ddof=1)
        ll = float(mean_val - sigma * std_val)
        ul = float(mean_val + sigma * std_val)

    all_values_combined = []
    lot_values: dict = {}
    for lot in ordered_lots:
        vals = lot_raw_values.get(lot.id, np.array([]))
        filtered = apply_filter(vals, filter_type, ll, ul, sigma, custom_min, custom_max)
        lot_values[lot.id] = filtered
        all_values_combined.extend(filtered.tolist())

    all_arr = np.array(all_values_combined)

    # Use calc_hist_edges unconditionally to handle 0/1-point and out-of-limit data consistently with ParamView
    global_edges, exceeds_limit, ll_bin_index, ul_bin_index = calc_hist_edges(all_arr, ll, ul)

    global_edges_list = [round(float(e), 6) for e in global_edges.tolist()]

    result = []
    for lot in ordered_lots:
        vals = lot_values.get(lot.id, np.array([]))
        if len(vals) > 0:
            counts, _ = np.histogram(vals, bins=global_edges)
            counts_list = counts.tolist()
        else:
            counts_list = [0] * (len(global_edges) - 1)
        stats = calc_param_stats(vals, ll, ul, len(vals)) if len(vals) > 0 else {}
        result.append({
            "lot_id": lot.id,
            "filename": lot.filename,
            "wafer_id": lot.wafer_id or "",
            "lot_id_str": lot.lot_id or "",
            "mp_tester": lot.mp_tester or "",
            "probecard": lot.probecard or "",
            "counts": counts_list,
            "histogram": {
                "counts": counts_list,
                "edges": global_edges_list,
            },
            "stats": stats,
        })

    overall_stats = calc_param_stats(all_arr, ll, ul, len(all_arr)) if len(all_arr) > 0 else {}

    return {
        "param_name": param_name,
        "unit": unit,
        "lower_limit": ll,
        "upper_limit": ul,
        "global_edges": global_edges_list,
        "exceeds_limit": exceeds_limit,
        "ll_bin_index": ll_bin_index,
        "ul_bin_index": ul_bin_index,
        "lots": result,
        "overall_stats": overall_stats,
    }


@router.get("/multi/bin_summary")
def get_multi_lot_bin_summary(
    lot_ids: str = Query(...),
    data_range: str = Query("final"),
    db: Session = Depends(get_db),
):
    """
    多LOT Bin汇总：行=Bin，列=各LOT
    """
    ids = [int(x) for x in lot_ids.split(",") if x.strip()]
    lots = db.query(Lot).filter(Lot.id.in_(ids)).all()
    lot_map = {l.id: l for l in lots}
    ordered_lots = [lot_map[i] for i in ids if i in lot_map]

    # 收集所有 bin_number
    all_bin_numbers = set()
    lot_bin_data: dict = {}
    for lot in ordered_lots:
        bins = db.query(BinSummary).filter(
            BinSummary.lot_id == lot.id,
            BinSummary.site == 0,
            BinSummary.data_range == data_range
        ).all()
        lot_bin_data[lot.id] = {b.bin_number: b for b in bins}
        all_bin_numbers.update(b.bin_number for b in bins)

    sorted_bins = sorted(all_bin_numbers)

    # 获取 bin_name（从任意一个LOT）
    bin_names: dict = {}
    for lot in ordered_lots:
        for bn, b in lot_bin_data[lot.id].items():
            if bn not in bin_names:
                bin_names[bn] = b.bin_name

    rows = []
    for bn in sorted_bins:
        row = {
            "bin_number": bn,
            "bin_name": bin_names.get(bn, f"Bin{bn}"),
            "lots": {}
        }
        for lot in ordered_lots:
            b = lot_bin_data[lot.id].get(bn)
            row["lots"][str(lot.id)] = {
                "count": b.count if b else 0,
                "pct": b.percentage if b else 0.0,
                "comment": b.comment if b else "",
            }
        rows.append(row)

    return {
        "lots": [{"id": l.id, "filename": l.filename, "lot_id": l.lot_id, "wafer_id": l.wafer_id, "product_name": l.product_name} for l in ordered_lots],
        "bins": rows,
    }


@router.get("/multi/wafer_bin_maps")
def get_multi_lot_wafer_bin_maps(
    lot_ids: str = Query(...),
    data_range: str = Query("final"),
    db: Session = Depends(get_db),
):
    """
    多LOT Wafer Bin Map，每个LOT返回独立的 map 数据
    """
    ids = [int(x) for x in lot_ids.split(",") if x.strip()]
    lots = db.query(Lot).filter(Lot.id.in_(ids)).all()
    lot_map = {l.id: l for l in lots}
    ordered_lots = [lot_map[i] for i in ids if i in lot_map]

    result = []
    for lot in ordered_lots:
        if not lot.parquet_path or not os.path.exists(lot.parquet_path):
            result.append({"lot_id": lot.id, "filename": lot.filename, "has_map": False, "data": []})
            continue
        df = pd.read_parquet(lot.parquet_path)
        if lot.data_type != 'CP' or 'X_COORD' not in df.columns or 'Y_COORD' not in df.columns:
            result.append({"lot_id": lot.id, "filename": lot.filename, "has_map": False, "data": []})
            continue
        df = df.dropna(subset=['X_COORD', 'Y_COORD', 'SOFT_BIN'])
        # 只要存在坐标列，就进行去重和地图显示
        has_map = lot.data_type == 'CP' and 'X_COORD' in df.columns and 'Y_COORD' in df.columns
        if has_map:
            if data_range == 'final':
                df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='last')
            elif data_range == 'original':
                df = df.drop_duplicates(subset=['X_COORD', 'Y_COORD'], keep='first')

        tmp = df[['X_COORD', 'Y_COORD', 'SOFT_BIN']].copy()
        tmp.columns = ['x', 'y', 'bin']
        tmp['x'] = tmp['x'].astype(int)
        tmp['y'] = tmp['y'].astype(int)
        tmp['bin'] = tmp['bin'].astype(int)
        result.append({
            "lot_id": lot.id,
            "filename": lot.filename,
            "lot_id_str": lot.lot_id,
            "wafer_id": lot.wafer_id,
            "has_map": has_map,
            "data": tmp.to_dict('records'),
        })

    return {"maps": result}

@router.get("/idle_check/config")
def get_idle_check_config(
    program_name: str,
    lot_id: Optional[int] = Query(None),
    db: Session = Depends(get_db)
):
    """
    Get Idle Check configuration for a program along with all available test parameters.
    """
    config = db.query(IdleCheckConfig).filter(IdleCheckConfig.program_name == program_name).first()
    selected_params = config.params if config else []
    threshold = config.threshold if config else 2

    # Retrieve all available parameters for this program or lot
    all_params = []
    lot = None
    if lot_id:
        lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot:
        lot = (
            db.query(Lot)
            .filter(Lot.program == program_name, Lot.parquet_path.isnot(None), Lot.status != 'deleted')
            .order_by(Lot.id.desc())
            .first()
        )

    if lot and lot.parquet_path and os.path.exists(lot.parquet_path):
        try:
            df = pd.read_parquet(lot.parquet_path)
            meta_cols = {
                'SERIES', 'SITE_NUM', 'SOFT_BIN', 'HARD_BIN', 'T_TIME', 'TEST_NUM',
                'Cor_X', 'Cor_Y', 'X_COORD', 'Y_COORD', 'Product_name', 'Product_sub_name',
                'Version_Flag', 'Pgs_Flag', 'Tempera_Flag', 'Efuse_Flag', 'AMR_Flag',
                'Board_ID', 'DUT', 'BIN_NO', 'DUT_NO', 'DUT_ID', 'fingerprint', 'is_alarm',
                'chip_id', 'CHIP_NO', 'calc_chip_id'
            }
            all_params = [c for c in df.columns if c not in meta_cols]
        except Exception as e:
            print(f"[get_idle_check_config] Error reading parquet: {e}")

    if not all_params and lot:
        items = db.query(TestItem.item_name).filter(TestItem.lot_id == lot.id, TestItem.site == 0).all()
        all_params = [it[0] for it in items]

    if not all_params:
        all_params = selected_params
    else:
        for p in selected_params:
            if p not in all_params:
                all_params.append(p)

    return {
        "program_name": program_name,
        "params": selected_params,
        "threshold": threshold,
        "all_params": all_params
    }

@router.post("/idle_check/config")
def set_idle_check_config(config_in: IdleCheckConfigCreate, db: Session = Depends(get_db)):
    config = db.query(IdleCheckConfig).filter(IdleCheckConfig.program_name == config_in.program_name).first()
    if config:
        config.params = config_in.params
        config.threshold = config_in.threshold
    else:
        config = IdleCheckConfig(
            program_name=config_in.program_name,
            params=config_in.params,
            threshold=config_in.threshold
        )
        db.add(config)
    db.commit()
    db.refresh(config)

    # 异步在后台为该 Program 下的所有 LOT 重新计算 Check 状态
    import threading
    def recalc_lots():
        from app.core.database import SessionLocal
        from app.models.lot import Lot
        from app.services.stats import run_lot_auto_check
        from sqlalchemy import or_
        recalc_db = SessionLocal()
        try:
            lots = recalc_db.query(Lot).filter(
                Lot.program == config_in.program_name,
                Lot.status == 'processed',
                or_(Lot.check_status != 'green', Lot.check_status.is_(None))
            ).all()
            for lot in lots:
                status = run_lot_auto_check(lot, recalc_db)
                if status:
                    lot.check_status = status
            recalc_db.commit()
            print(f"[config] 异步为程序 {config_in.program_name} 下的 {len(lots)} 个 LOT 重算 Check 状态成功")
        except Exception as e:
            print(f"[config] 异步重算 Check 状态失败: {e}")
        finally:
            recalc_db.close()
            
    threading.Thread(target=recalc_lots, daemon=True).start()

    return config


class RecalcRequest(BaseModel):
    ids: List[int]

@router.post("/idle_check/recalc")
def trigger_idle_check_recalc(
    req: RecalcRequest = Body(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    from app.services.stats import run_lot_auto_check
    from app.models.lot import Lot
    from sqlalchemy import or_
    
    try:
        if current_user.role in ['admin', 'eng']:
            lots = db.query(Lot).filter(
                Lot.id.in_(req.ids),
                Lot.status == 'processed',
                or_(Lot.check_status != 'green', Lot.check_status.is_(None))
            ).all()
        else:
            lots = db.query(Lot).filter(
                Lot.id.in_(req.ids),
                Lot.status == 'processed',
                or_(Lot.check_status != 'green', Lot.check_status.is_(None)),
                or_(Lot.user_id == current_user.id, Lot.data_source == 'ftp')
            ).all()
            
        updated_count = 0
        for lot in lots:
            status = run_lot_auto_check(lot, db)
            if status:
                lot.check_status = status
                updated_count += 1
        db.commit()
        return {"success": True, "message": f"成功重算选中的 {len(lots)} 个 Lot，其中更新了 {updated_count} 个 Lot 的状态。已自动跳过状态为绿色的 Lot。"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"重算失败: {str(e)}")

@router.get("/lot/{lot_id}/idle_check")
def perform_idle_check(
    lot_id: int, 
    threshold: Optional[int] = Query(None),
    data_filter: str = Query("all"), # "all" or "pass_only"
    weights: Optional[str] = Query(None), # 逗号分隔的权重字符串
    db: Session = Depends(get_db)
):
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot or not lot.parquet_path:
        raise HTTPException(status_code=404, detail="数据不存在")

    # 获取程序的配置
    config = db.query(IdleCheckConfig).filter(IdleCheckConfig.program_name == lot.program).first()
    if not config or not config.params:
        # 如果没有配置，返回空列表，前端引导选择参数
        return {"lot_id": lot_id, "program": lot.program, "data": [], "has_config": False}

    df = pd.read_parquet(lot.parquet_path)
    
    # 数据过滤
    if data_filter == 'pass_only' and 'SOFT_BIN' in df.columns:
        df = df[df['SOFT_BIN'].isin([1, 2])].copy()
    
    # 我们需要原始顺序来检测 Handler 压死
    # 如果有坐标，我们也保留，但不去重
    
    selected_params = [p for p in config.params if p in df.columns]
    if not selected_params:
         return {"lot_id": lot_id, "program": lot.program, "data": [], "has_config": True, "error": "选中的参数在数据中不存在"}

    # 解析自定义权重
    use_weights = []
    if weights:
        try:
            use_weights = [int(w) for w in weights.split(',')]
        except:
            use_weights = []
            
    if not use_weights or len(use_weights) < len(selected_params):
        use_weights = [i + 1 for i in range(len(selected_params))]

    # 计算指纹值: fingerprint = sum(val[i] * weight[i])
    # 转换为 float 处理 NaN
    param_data = df[selected_params].astype(float)
    fingerprints = []
    for i, p in enumerate(selected_params):
        fingerprints.append(param_data[p] * use_weights[i])
    
    df['fingerprint'] = pd.concat(fingerprints, axis=1).sum(axis=1)
    
    # 检测连续重复
    use_threshold = threshold if threshold is not None else config.threshold
    
    # 标记报警
    df['is_alarm'] = False
    
    # 获取 SITE_NUM，如果没有则默认为 Site 0
    site_col = 'SITE_NUM' if 'SITE_NUM' in df.columns else None
    
    if site_col:
        sites = df[site_col].unique()
        for site in sites:
            site_mask = df[site_col] == site
            site_df = df[site_mask].copy()
            # 这里的 site_df 已经保持了原始索引顺序
            fp_values = site_df['fingerprint'].values
            alarm_mask = np.zeros(len(fp_values), dtype=bool)
            
            n = len(fp_values)
            if n > 0:
                count = 1
                for i in range(1, n):
                    if fp_values[i] == fp_values[i-1] and not np.isnan(fp_values[i]):
                        count += 1
                    else:
                        if count >= use_threshold:
                            alarm_mask[i-count : i] = True
                        count = 1
                if count >= use_threshold:
                    alarm_mask[n-count : n] = True
            
            # 将报警标记回原 df
            df.loc[site_mask, 'is_alarm'] = alarm_mask
    else:
        # 无 Site 信息的情况（单 Site）
        fp_values = df['fingerprint'].values
        n = len(fp_values)
        if n > 0:
            count = 1
            for i in range(1, n):
                if fp_values[i] == fp_values[i-1] and not np.isnan(fp_values[i]):
                    count += 1
                else:
                    if count >= use_threshold:
                        df.iloc[i-count : i, df.columns.get_loc('is_alarm')] = True
                    count = 1
            if count >= use_threshold:
                df.iloc[n-count : n, df.columns.get_loc('is_alarm')] = True

    # 准备返回数据
    cols = ['fingerprint', 'is_alarm']
    if site_col: cols.append(site_col)
    if 'X_COORD' in df.columns: cols.append('X_COORD')
    if 'Y_COORD' in df.columns: cols.append('Y_COORD')
    
    result_df = df[cols].copy()
    result_df['index'] = range(len(result_df))
    
    return {
        "lot_id": lot_id,
        "program": lot.program,
        "has_config": True,
        "params": selected_params,
        "weights": use_weights[:len(selected_params)],
        "threshold": use_threshold,
        "data_filter": data_filter,
        "has_sites": site_col is not None,
        "data": result_df.to_dict('records')
    }

@router.post("/lot/{lot_id}/idle_check/export/start")
def start_idle_check_export(
    lot_id: int,
    background_tasks: BackgroundTasks,
    threshold: Optional[int] = Query(None),
    data_filter: str = Query("all"),
    weights: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    task_id = str(uuid.uuid4())
    export_tasks[task_id] = {"status": "processing", "progress": 0, "result": None}
    background_tasks.add_task(run_idle_check_export_task, lot_id, threshold, data_filter, task_id, db, weights)
    return {"task_id": task_id}

@router.get("/idle_check/export/status/{task_id}")
def get_idle_check_export_status(task_id: str):
    if task_id not in export_tasks:
        raise HTTPException(status_code=404, detail="任务不存在")
    task = export_tasks[task_id]
    return {
        "status": task["status"],
        "progress": task["progress"],
        "error": task.get("error")
    }

@router.get("/idle_check/export/download/{task_id}")
def download_idle_check_export(
    task_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if task_id not in export_tasks or export_tasks[task_id]["status"] != "completed":
        raise HTTPException(status_code=404, detail="文件未就绪")
    
    task = export_tasks[task_id]
    output = task["result"]
    filename = task.get("filename", "IdleCheck_Report.xlsx")
    
    record_user_log(
        db=db,
        action="DOWNLOAD",
        target_type="REPORT",
        target_name=filename,
        user=current_user,
        request=request,
        detail=f"Downloaded idle check export report ({filename})",
    )

    # 重新包装为 BytesIO
    output.seek(0)
    encoded_filename = quote(filename)
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_filename}",
            "Access-Control-Expose-Headers": "Content-Disposition"
        }
    )

def run_idle_check_export_task(lot_id: int, threshold: Optional[int], data_filter: str, task_id: str, db: Session, weights: Optional[str] = None):
    try:
        export_tasks[task_id]["progress"] = 10
        # 复用计算逻辑
        check_res = perform_idle_check(lot_id, threshold, data_filter, weights, db)
        export_tasks[task_id]["progress"] = 30
        
        lot = db.query(Lot).filter(Lot.id == lot_id).first()
        df = pd.read_parquet(lot.parquet_path)
        if data_filter == 'pass_only' and 'SOFT_BIN' in df.columns:
            df = df[df['SOFT_BIN'].isin([1, 2])].copy()
            
        export_tasks[task_id]["progress"] = 50
        
        # 标记并过滤报警行
        alarms = [d['is_alarm'] for d in check_res['data']]
        df['is_alarm'] = alarms
        
        # 仅保留报警相关的行，同时保留原数据所有的表头
        df = df[df['is_alarm'] == True].copy()
        
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
            df.to_excel(writer, index=False, sheet_name='IdleCheck_Alarms')
            workbook = writer.book
            worksheet = writer.sheets['IdleCheck_Alarms']
            
            # 格式：报警行第一列（在此对应第二列）变红
            alarm_format = workbook.add_format({'bg_color': '#FF0000', 'font_color': '#FFFFFF'})
            
            total_rows = len(df)
            if total_rows > 0 and len(df.columns) > 1:
                for i in range(total_rows):
                    worksheet.write(i + 1, 1, df.iloc[i, 1], alarm_format)
                    
                    # 模拟进度 50% -> 95%
                    if i % 100 == 0:
                        export_tasks[task_id]["progress"] = 50 + int((i / total_rows) * 45)
            else:
                export_tasks[task_id]["progress"] = 95
                    
        output.seek(0)
        export_tasks[task_id].update({
            "status": "completed",
            "progress": 100,
            "result": output,
            "filename": f"IdleCheck_Alarms_{lot.filename}.xlsx"
        })
    except Exception as e:
        import traceback
        traceback.print_exc()
        export_tasks[task_id].update({"status": "failed", "error": str(e)})

# 原有的直接下载路由保留，作为兼容或快速下载
@router.get("/lot/{lot_id}/idle_check/export")
def export_idle_check(
    lot_id: int,
    threshold: Optional[int] = Query(None),
    data_filter: str = Query("all"),
    db: Session = Depends(get_db)
):
    # 此处逻辑建议统一使用异步导出。为了兼容性，我们简单实现一个同步导出。
    # 创建一个临时任务 ID
    import uuid
    task_id = str(uuid.uuid4())
    export_tasks[task_id] = {"status": "processing", "progress": 0}
    
    # 既然是同步接口，直接调用任务逻辑（这里会阻塞直到完成，适合小文件）
    run_idle_check_export_task(lot_id, threshold, data_filter, task_id, db)
    
    task = export_tasks.get(task_id)
    if task and task.get("status") == "completed":
        from fastapi.responses import StreamingResponse
        import urllib.parse
        filename = task["filename"]
        encoded_filename = urllib.parse.quote(filename)
        return StreamingResponse(
            task["result"],
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_filename}"
            }
        )
    else:
        raise HTTPException(status_code=500, detail=task.get("error", "导出失败"))

@router.get("/lot/{lot_id}/site_corr")
def get_site_corr_analysis(
    lot_id: int,
    params: Optional[str] = Query(None),
    weights: Optional[str] = Query(None),
    exclude_chips: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    """Site correlation analysis aligned by common sample numbers across sites."""
    from app.services.site_corr import build_site_corr_response
    return build_site_corr_response(lot_id, params, weights, exclude_chips, db)


@router.post("/lot/{lot_id}/idle_check/corr")
def perform_corr_processing(
    lot_id: int,
    threshold: Optional[int] = Query(None),
    data_filter: str = Query("all"),
    weights: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    """
    Correlation processing:
    1. Check for Site Correlation step-shift pattern (Sites 1..16 and Sites 17..32)
    2. Fallback to fingerprint value matching across sites
    3. Align data and re-index TEST_NUM / CHIP_NO
    4. Save as new aligned LOT with suffix '_corr'
    """
    lot = db.query(Lot).filter(Lot.id == lot_id).first()
    if not lot or not lot.parquet_path:
        raise HTTPException(status_code=404, detail="Lot data not found")

    df = pd.read_parquet(lot.parquet_path)
    if 'SITE_NUM' not in df.columns:
        raise HTTPException(status_code=400, detail="Missing SITE_NUM column in lot data")

    df['SITE_NUM'] = df['SITE_NUM'].astype(int)
    if 'SERIES' in df.columns:
        df['SERIES'] = df['SERIES'].astype(int)

    # Data filter
    if data_filter == 'pass_only' and 'SOFT_BIN' in df.columns:
        df = df[df['SOFT_BIN'].isin([1, 2, '1', '2'])].copy()

    # Try step-shift alignment first if SERIES is present
    aligned_rows = []
    if 'SERIES' in df.columns:
        sites = sorted(df['SITE_NUM'].unique().tolist())

        # Group 1: Sites 1..16
        df1 = df[(df['SITE_NUM'] >= 1) & (df['SITE_NUM'] <= 16)].copy()
        if len(df1) > 0:
            df1['calc_chip_id'] = df1['SERIES'] + (16 - df1['SITE_NUM'])
            counts1 = df1.groupby('calc_chip_id')['SITE_NUM'].nunique()
            full_chips1 = sorted(counts1[counts1 == 16].index.tolist())
            for chip_idx, cid in enumerate(full_chips1):
                chip_rows = df1[df1['calc_chip_id'] == cid].sort_values('SITE_NUM').copy()
                chip_rows['CHIP_NO'] = chip_idx + 1
                chip_rows['TEST_NUM'] = chip_idx + 1
                aligned_rows.append(chip_rows)

        # Group 2: Sites 17..32
        df2 = df[(df['SITE_NUM'] >= 17) & (df['SITE_NUM'] <= 32)].copy()
        if len(df2) > 0:
            df2['calc_chip_id'] = df2['SERIES'] + (32 - df2['SITE_NUM'])
            counts2 = df2.groupby('calc_chip_id')['SITE_NUM'].nunique()
            full_chips2 = sorted(counts2[counts2 == 16].index.tolist())
            for chip_idx, cid in enumerate(full_chips2):
                chip_rows = df2[df2['calc_chip_id'] == cid].sort_values('SITE_NUM').copy()
                chip_rows['CHIP_NO'] = chip_idx + 1
                chip_rows['TEST_NUM'] = chip_idx + 1
                aligned_rows.append(chip_rows)

    if aligned_rows:
        new_df = pd.concat(aligned_rows, ignore_index=True)
    else:
        # Fallback to Fingerprint matching
        config = db.query(IdleCheckConfig).filter(IdleCheckConfig.program_name == lot.program).first()
        if not config or not config.params:
            raise HTTPException(status_code=400, detail="Fingerprint parameters not configured for this program")

        selected_params = [p for p in config.params if p in df.columns]
        if not selected_params:
            raise HTTPException(status_code=400, detail="Selected parameters missing in dataset")

        use_weights = []
        if weights:
            try: use_weights = [int(w) for w in weights.split(',')]
            except: use_weights = []
        if not use_weights or len(use_weights) < len(selected_params):
            use_weights = [i + 1 for i in range(len(selected_params))]

        param_data = df[selected_params].astype(float)
        fingerprints = [param_data[p] * use_weights[i] for i, p in enumerate(selected_params)]
        df['fingerprint'] = pd.concat(fingerprints, axis=1).sum(axis=1)

        sites = sorted(df['SITE_NUM'].unique().tolist())
        site_dfs = {site: df[df['SITE_NUM'] == site] for site in sites}
        site_fps = {site: set(site_dfs[site]['fingerprint'].dropna().unique()) for site in sites}

        common_fps = set.intersection(*site_fps.values())
        if not common_fps:
            raise HTTPException(status_code=400, detail="No matching common fingerprints found across sites")

        ref_site = sites[0]
        ordered_fps = []
        seen = set()
        for fp in site_dfs[ref_site]['fingerprint']:
            if fp in common_fps and fp not in seen:
                ordered_fps.append(fp)
                seen.add(fp)

        fp_rows = []
        for i, fp in enumerate(ordered_fps):
            test_num = i + 1
            for site in sites:
                match = site_dfs[site][site_dfs[site]['fingerprint'] == fp].head(1).copy()
                match['TEST_NUM'] = test_num
                fp_rows.append(match)

        new_df = pd.concat(fp_rows, ignore_index=True)

    # Create new Lot
    new_filename = f"{lot.filename}_corr"
    new_lot = Lot(
        filename=new_filename,
        product_name=lot.product_name,
        lot_id=lot.lot_id,
        wafer_id=lot.wafer_id,
        program=lot.program,
        test_machine=lot.test_machine,
        handler=lot.handler,
        data_type=lot.data_type,
        test_date=lot.test_date,
        status='processing',
        data_source='manual',
        storage_type='local',
        upload_date=datetime.now(timezone.utc),
    )
    db.add(new_lot)
    db.commit()
    db.refresh(new_lot)

    # Save parquet file
    parquet_dir = os.path.join(UPLOAD_DIR, 'parquet')
    os.makedirs(parquet_dir, exist_ok=True)
    parquet_path = os.path.join(parquet_dir, f"lot_{new_lot.id}.parquet")
    new_df.to_parquet(parquet_path, index=False)
    new_lot.parquet_path = parquet_path
    db.commit()

    # Save summary statistics
    ref_items = db.query(TestItem).filter(TestItem.lot_id == lot.id, TestItem.site == 0).all()
    param_names = [it.item_name for it in ref_items]
    param_ll = {it.item_name: it.lower_limit for it in ref_items}
    param_ul = {it.item_name: it.upper_limit for it in ref_items}
    param_units = {it.item_name: it.unit for it in ref_items}
    
    bin_rows = db.query(BinSummary).filter(BinSummary.lot_id == lot.id, BinSummary.site == 0, BinSummary.data_range == 'final').all()
    bin_definitions = {b.bin_number: {'name': b.bin_name} for b in bin_rows}

    from app.services.parsers.base import ParsedData
    from app.services.stats import save_stats_to_db
    
    parsed = ParsedData(
        data=new_df,
        param_names=param_names,
        param_ll=param_ll,
        param_ul=param_ul,
        param_units=param_units,
        bin_definitions=bin_definitions,
    )

    save_stats_to_db(new_lot, parsed, db, [1, 2])

    new_lot.status = 'processed'
    new_lot.finish_date = datetime.now(timezone.utc)
    db.commit()

    return {"id": new_lot.id, "filename": new_lot.filename}


class TrimOptimizationRequest(BaseModel):
    lot_ids: List[int]
    param_name: Optional[str] = None
    pre_param: Optional[str] = None
    post_param: Optional[str] = None
    post_bit_param: Optional[str] = None
    target_param: Optional[str] = None
    target: Optional[float] = None
    lsl: Optional[float] = None
    usl: Optional[float] = None
    trim_min: int = 0
    trim_max: int = 31
    search_range: int = 3
    data_range: str = "final"
    filter_type: str = "all"


@router.post("/trim_optimization/analyze")
def analyze_trim_optimization(
    req: TrimOptimizationRequest,
    db: Session = Depends(get_db),
):
    """
    Execute Trim Optimization analysis for single lot or multi lots.
    """
    from app.services.trim_optimization.service import run_trim_optimization
    res = run_trim_optimization(
        db=db,
        lot_ids=req.lot_ids,
        param_name=req.param_name,
        pre_param=req.pre_param,
        post_param=req.post_param,
        post_bit_param=req.post_bit_param,
        target_param=req.target_param,
        target=req.target,
        lsl=req.lsl,
        usl=req.usl,
        trim_min=req.trim_min,
        trim_max=req.trim_max,
        search_range=req.search_range,
        data_range=req.data_range,
        filter_type=req.filter_type,
    )
    if res.get("status") == "error":
        raise HTTPException(status_code=400, detail="; ".join(res.get("errors", ["Optimization failed"])))
    return res


@router.post("/trim_optimization/export")
def export_trim_optimization(
    req: TrimOptimizationRequest,
    db: Session = Depends(get_db),
):
    """
    Export 6-sheet Trim Optimization Excel report.
    """
    from app.services.trim_optimization.service import run_trim_optimization
    from app.services.trim_optimization.export import export_trim_optimization_excel
    res = run_trim_optimization(
        db=db,
        lot_ids=req.lot_ids,
        param_name=req.param_name,
        pre_param=req.pre_param,
        post_param=req.post_param,
        post_bit_param=req.post_bit_param,
        target_param=req.target_param,
        target=req.target,
        lsl=req.lsl,
        usl=req.usl,
        trim_min=req.trim_min,
        trim_max=req.trim_max,
        search_range=req.search_range,
        data_range=req.data_range,
        filter_type=req.filter_type,
    )
    if res.get("status") == "error":
        raise HTTPException(status_code=400, detail="; ".join(res.get("errors", ["Optimization failed"])))

    excel_buf = export_trim_optimization_excel(res)
    filename = f"Trim_Optimization_{req.param_name or 'report'}.xlsx"
    return StreamingResponse(
        excel_buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{quote(filename)}"'},
    )



class AiAnalysisResultPayload(BaseModel):
    session_id: Optional[str] = None
    analyzed_at: Optional[str] = None
    title: Optional[str] = None
    selected_params: Optional[List[str]] = None
    content_markdown: str = ""
    deliverables: Optional[List[dict]] = None


def _sanitize_ai_target_key(raw_key: str) -> str:
    import re
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", (raw_key or "").strip())
    return cleaned[:120] or "default"


@router.get("/ai_result/{target_key}")
def get_latest_ai_analysis_result(target_key: str):
    """Return the latest saved AI analysis result for a given lot or multi-lot view key."""
    import json
    safe_key = _sanitize_ai_target_key(target_key)
    filepath = os.path.join(AI_ANALYSIS_DIR, f"{safe_key}.json")
    if not os.path.isfile(filepath):
        return {"exists": False, "result": None}
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not data.get("content_markdown"):
            return {"exists": False, "result": None}
        return {"exists": True, "result": data}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to read AI analysis result: {exc}")


@router.post("/ai_result/{target_key}")
def save_latest_ai_analysis_result(target_key: str, payload: AiAnalysisResultPayload):
    """Persist and overwrite the latest AI analysis result for a given lot or multi-lot view key."""
    import json
    safe_key = _sanitize_ai_target_key(target_key)
    filepath = os.path.join(AI_ANALYSIS_DIR, f"{safe_key}.json")
    record = {
        "target_key": safe_key,
        "session_id": payload.session_id or "",
        "analyzed_at": payload.analyzed_at or datetime.now(timezone.utc).isoformat(),
        "title": payload.title or "",
        "selected_params": payload.selected_params or [],
        "content_markdown": payload.content_markdown or "",
        "deliverables": payload.deliverables or [],
    }
    try:
        os.makedirs(AI_ANALYSIS_DIR, exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2)
        return {"ok": True, "result": record}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to save AI analysis result: {exc}")
