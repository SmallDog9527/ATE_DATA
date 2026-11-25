import re
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.database import get_db

router = APIRouter(prefix="/ai-db", tags=["ai-db"])

MAX_ROWS_LIMIT = 5000
DEFAULT_MAX_ROWS = 1000
STATEMENT_TIMEOUT_MS = 15000

FORBIDDEN_SQL_KEYWORDS = (
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "TRUNCATE",
    "CREATE",
    "REPLACE",
    "GRANT",
    "REVOKE",
    "COPY",
    "EXECUTE",
    "CALL",
    "DO",
    "VACUUM",
    "ANALYZE",
    "LOCK",
    "SET",
    "COMMENT",
    "MERGE",
    "UPSERT",
    "REINDEX",
    "CLUSTER",
    "REFRESH",
    "LISTEN",
    "NOTIFY",
    "UNLISTEN",
    "PREPARE",
    "DEALLOCATE",
    "BEGIN",
    "COMMIT",
    "ROLLBACK",
    "SAVEPOINT",
)

FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(" + "|".join(FORBIDDEN_SQL_KEYWORDS) + r")\b",
    re.IGNORECASE,
)


class SqlQueryBody(BaseModel):
    """Request payload for read-only SQL query execution."""
    sql: str = Field(..., min_length=1, description="Read-only SELECT or WITH SQL query")
    max_rows: int = Field(DEFAULT_MAX_ROWS, ge=1, le=MAX_ROWS_LIMIT)


class LotParamStatsBody(BaseModel):
    """Request payload for structured lot and site-level parameter statistics query."""
    product: Optional[str] = Field(None, description="Product name keyword (ILIKE)")
    programs: Optional[List[str]] = Field(None, description="Program name keywords (OR ILIKE match)")
    probecard: Optional[str] = Field(None, description="ProbeCard keyword (ILIKE)")
    lot_id: Optional[str] = Field(None, description="Lot ID keyword (ILIKE)")
    data_type: Optional[str] = Field(None, description="CP or FT")
    min_die_count: Optional[int] = Field(None, ge=0, description="Minimum die_count per wafer/lot")
    recent_wafers_per_card: Optional[int] = Field(None, ge=1, le=100, description="Top N most recent wafers per probecard")
    limit_wafers: int = Field(200, ge=1, le=1000, description="Max wafers to include when not grouped per card")
    param_names: Optional[List[str]] = Field(None, description="Exact test item names to retrieve")
    sites: Optional[List[int]] = Field(None, description="Site numbers, e.g. [1, 2, 3, 4] or [0]")
    date_from: Optional[str] = Field(None, description="Start test_date (YYYY-MM-DD)")
    date_to: Optional[str] = Field(None, description="End test_date (YYYY-MM-DD)")
    require_test_items: bool = Field(True, description="Exclude summary-only rows without test_items")


def _strip_comments_and_strings(sql: str) -> str:
    """Remove SQL comments and single-quoted string literals for safe keyword inspection."""
    no_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    no_line = re.sub(r"--[^\r\n]*", " ", no_block)
    no_strings = re.sub(r"'(?:''|[^'])*'", "''", no_line)
    return no_strings


def _validate_readonly_sql(raw_sql: str) -> str:
    """Validate that the SQL statement is a single read-only SELECT/WITH query."""
    sql = (raw_sql or "").strip()
    if not sql:
        raise HTTPException(status_code=400, detail="SQL query cannot be empty")

    # Strip trailing semicolons and check for stacked statements
    sql_no_trailing = sql.rstrip(";").strip()
    if not sql_no_trailing:
        raise HTTPException(status_code=400, detail="SQL query cannot be empty")

    cleaned = _strip_comments_and_strings(sql_no_trailing).strip()
    if ";" in cleaned:
        raise HTTPException(
            status_code=400,
            detail="Multiple SQL statements are not allowed in read-only query mode",
        )

    upper_start = cleaned.lstrip("(").strip().upper()
    if not (upper_start.startswith("SELECT") or upper_start.startswith("WITH")):
        raise HTTPException(
            status_code=400,
            detail="Only read-only SELECT or WITH queries are permitted",
        )

    match = FORBIDDEN_SQL_PATTERN.search(cleaned)
    if match:
        raise HTTPException(
            status_code=400,
            detail=f"Forbidden SQL keyword detected in read-only mode: {match.group(1).upper()}",
        )

    if re.search(r"\bSELECT\b.*\bINTO\b", cleaned, re.IGNORECASE | re.DOTALL):
        raise HTTPException(
            status_code=400,
            detail="SELECT INTO is not permitted in read-only mode",
        )

    return sql_no_trailing


def _serialize_value(val: Any) -> Any:
    """Convert database cell values into JSON-serializable primitives."""
    if val is None:
        return None
    if isinstance(val, Enum):
        return val.value
    if isinstance(val, (datetime, date)):
        return val.isoformat(sep=" ") if isinstance(val, datetime) else val.isoformat()
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (bytes, bytearray)):
        return val.decode("utf-8", errors="replace")
    return val


@router.get("/schema")
def get_database_schema(db: Session = Depends(get_db)):
    """Return core PostgreSQL table schemas and business notes for AI database queries."""
    tables = [
        "lots",
        "test_items",
        "bin_summary",
        "product_mappings",
        "program_bin_names",
        "pgs_uploads",
        "osat_device_mappings",
        "reports",
    ]
    rows = db.execute(
        text(
            """
            SELECT table_name, column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = ANY(:tables)
            ORDER BY table_name, ordinal_position
            """
        ),
        {"tables": tables},
    ).fetchall()

    schema_map: Dict[str, List[Dict[str, str]]] = {t: [] for t in tables}
    for r in rows:
        schema_map.setdefault(r[0], []).append(
            {
                "column": r[1],
                "type": r[2],
                "nullable": r[3],
            }
        )

    return {
        "database": "chip_data (PostgreSQL, read-only)",
        "tables": schema_map,
        "notes": [
            "Always filter lots.status = 'processed' to exclude deleted, pending, or failed records.",
            "Summary Excel rows in lots may have probecard and die_count populated while having 0 rows in test_items.",
            "Raw CSV test records have both probecard (auto-linked from Summary) and test_items rows.",
            "When querying parameter mean/stdev/cpk, join test_items ti ON ti.lot_id = l.id (or filter EXISTS in test_items).",
            "test_items.site: 0 = All Sites combined, 1 = Site 1, 2 = Site 2, 3 = Site 3, 4 = Site 4, etc.",
        ],
    }


@router.post("/query")
def execute_readonly_query(body: SqlQueryBody, db: Session = Depends(get_db)):
    """Execute a validated read-only SQL query inside a PostgreSQL READ ONLY transaction."""
    sql = _validate_readonly_sql(body.sql)
    max_rows = min(max(body.max_rows, 1), MAX_ROWS_LIMIT)

    try:
        db.execute(text("SET TRANSACTION READ ONLY"))
        db.execute(text(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT_MS}'"))
        result = db.execute(text(sql))
        columns = list(result.keys())
        fetched = result.fetchmany(max_rows + 1)
        truncated = len(fetched) > max_rows
        rows_slice = fetched[:max_rows]
        serialized_rows = [
            {col: _serialize_value(row[idx]) for idx, col in enumerate(columns)}
            for row in rows_slice
        ]
        return {
            "ok": True,
            "columns": columns,
            "row_count": len(serialized_rows),
            "truncated": truncated,
            "max_rows": max_rows,
            "rows": serialized_rows,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Read-only SQL execution failed: {exc}")
    finally:
        db.rollback()


@router.post("/lot-param-stats")
def query_lot_param_stats(body: LotParamStatsBody, db: Session = Depends(get_db)):
    """Query wafers/lots and site-level test_items statistics with optional per-probecard top-N."""
    conditions = ["l.status = 'processed'"]
    params: Dict[str, Any] = {}

    if body.require_test_items:
        conditions.append("EXISTS (SELECT 1 FROM test_items ti_chk WHERE ti_chk.lot_id = l.id)")

    if body.product:
        conditions.append("l.product_name ILIKE :product")
        params["product"] = f"%{body.product.strip()}%"

    if body.programs:
        prog_clauses = []
        for idx, prog in enumerate(body.programs):
            p_clean = (prog or "").strip()
            if p_clean:
                key = f"prog_{idx}"
                prog_clauses.append(f"l.program ILIKE :{key}")
                params[key] = f"%{p_clean}%"
        if prog_clauses:
            conditions.append("(" + " OR ".join(prog_clauses) + ")")

    if body.probecard:
        conditions.append("l.probecard ILIKE :probecard")
        params["probecard"] = f"%{body.probecard.strip()}%"

    if body.lot_id:
        conditions.append("l.lot_id ILIKE :lot_id")
        params["lot_id"] = f"%{body.lot_id.strip()}%"

    if body.data_type:
        conditions.append("UPPER(l.data_type) = :data_type")
        params["data_type"] = body.data_type.strip().upper()

    if body.min_die_count is not None:
        conditions.append("l.die_count > :min_die_count")
        params["min_die_count"] = body.min_die_count

    if body.date_from:
        conditions.append("l.test_date >= :date_from")
        params["date_from"] = body.date_from.strip()

    if body.date_to:
        conditions.append("l.test_date <= :date_to")
        params["date_to"] = f"{body.date_to.strip()} 23:59:59"

    where_sql = " AND ".join(conditions)

    try:
        db.execute(text("SET TRANSACTION READ ONLY"))
        db.execute(text(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT_MS}'"))

        if body.recent_wafers_per_card:
            lot_sql = f"""
                WITH ranked AS (
                    SELECT
                        l.id, l.filename, l.product_name, l.lot_id, l.wafer_id,
                        l.program, COALESCE(NULLIF(TRIM(l.probecard), ''), 'UNKNOWN') AS probecard,
                        l.mp_tester, l.die_count, l.pass_count, l.fail_count,
                        l.yield_rate, l.data_type, l.test_date, l.osat_name,
                        ROW_NUMBER() OVER (
                            PARTITION BY COALESCE(NULLIF(TRIM(l.probecard), ''), 'UNKNOWN')
                            ORDER BY l.test_date DESC NULLS LAST, l.id DESC
                        ) AS rn
                    FROM lots l
                    WHERE {where_sql}
                )
                SELECT
                    id, filename, product_name, lot_id, wafer_id, program,
                    probecard, mp_tester, die_count, pass_count, fail_count,
                    yield_rate, data_type, test_date, osat_name
                FROM ranked
                WHERE rn <= :per_card
                ORDER BY probecard ASC, test_date DESC NULLS LAST, id DESC
            """
            params["per_card"] = body.recent_wafers_per_card
        else:
            lot_sql = f"""
                SELECT
                    l.id, l.filename, l.product_name, l.lot_id, l.wafer_id,
                    l.program, COALESCE(NULLIF(TRIM(l.probecard), ''), 'UNKNOWN') AS probecard,
                    l.mp_tester, l.die_count, l.pass_count, l.fail_count,
                    l.yield_rate, l.data_type, l.test_date, l.osat_name
                FROM lots l
                WHERE {where_sql}
                ORDER BY l.test_date DESC NULLS LAST, l.id DESC
                LIMIT :limit_wafers
            """
            params["limit_wafers"] = body.limit_wafers

        lot_rows = db.execute(text(lot_sql), params).mappings().all()
        wafers = [{k: _serialize_value(v) for k, v in dict(r).items()} for r in lot_rows]

        if not wafers:
            return {"ok": True, "wafer_count": 0, "wafers": [], "items": []}

        lot_ids = [w["id"] for w in wafers]
        ti_conditions = ["ti.lot_id = ANY(:lot_ids)"]
        ti_params: Dict[str, Any] = {"lot_ids": lot_ids}

        if body.param_names:
            clean_names = [p.strip() for p in body.param_names if p and p.strip()]
            if clean_names:
                ti_conditions.append("ti.item_name = ANY(:param_names)")
                ti_params["param_names"] = clean_names

        if body.sites is not None and len(body.sites) > 0:
            ti_conditions.append("ti.site = ANY(:sites)")
            ti_params["sites"] = body.sites

        ti_where = " AND ".join(ti_conditions)
        ti_sql = f"""
            SELECT
                ti.lot_id, ti.item_number, ti.item_name, ti.site, ti.unit,
                ti.lower_limit, ti.upper_limit, ti.exec_qty, ti.fail_count,
                ti.yield_rate, ti.mean, ti.stdev, ti.min_val, ti.max_val, ti.cpk
            FROM test_items ti
            WHERE {ti_where}
            ORDER BY ti.lot_id, ti.item_number, ti.site
            LIMIT {MAX_ROWS_LIMIT}
        """
        ti_rows = db.execute(text(ti_sql), ti_params).mappings().all()
        items = [{k: _serialize_value(v) for k, v in dict(r).items()} for r in ti_rows]

        return {
            "ok": True,
            "wafer_count": len(wafers),
            "item_count": len(items),
            "wafers": wafers,
            "items": items,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to query lot parameter stats: {exc}")
    finally:
        db.rollback()


@router.get("/yield-stats")
def get_db_yield_stats(
    product: str = Query("", description="Product name keyword"),
    data_type: str = Query("", description="Optional CP or FT filter"),
    db: Session = Depends(get_db),
):
    """Aggregate yield statistics directly from lots table."""
    conditions = ["status = 'processed'"]
    params: Dict[str, Any] = {}
    if product.strip():
        conditions.append("(product_name ILIKE :kw OR program ILIKE :kw)")
        params["kw"] = f"%{product.strip()}%"
    if data_type.strip():
        conditions.append("UPPER(data_type) = :dt")
        params["dt"] = data_type.strip().upper()

    where_sql = " AND ".join(conditions)
    try:
        db.execute(text("SET TRANSACTION READ ONLY"))
        row = db.execute(
            text(
                f"""
                SELECT
                    COUNT(*) AS total_records,
                    COUNT(DISTINCT lot_id) AS total_lots,
                    COALESCE(SUM(die_count), 0) AS total_tests,
                    COALESCE(SUM(pass_count), 0) AS total_pass,
                    COALESCE(SUM(fail_count), 0) AS total_fail,
                    MAX(test_date) AS latest_test_date
                FROM lots
                WHERE {where_sql}
                """
            ),
            params,
        ).mappings().first()

        total_tests = int(row["total_tests"] or 0) if row else 0
        total_pass = int(row["total_pass"] or 0) if row else 0
        yield_pct = round(total_pass / total_tests * 100, 2) if total_tests > 0 else 0.0

        return {
            "ok": True,
            "source": "postgresql",
            "product": product.strip(),
            "total_records": int(row["total_records"] or 0) if row else 0,
            "total_batches": int(row["total_lots"] or 0) if row else 0,
            "total_tests": total_tests,
            "total_pass": total_pass,
            "total_fail": int(row["total_fail"] or 0) if row else 0,
            "yield": yield_pct,
            "latest_test_date": _serialize_value(row["latest_test_date"]) if row else None,
        }
    finally:
        db.rollback()


@router.get("/batch-details")
def get_db_batch_details(
    batch_id: str = Query(..., description="Lot ID keyword"),
    program: str = Query("", description="Optional program keyword"),
    db: Session = Depends(get_db),
):
    """Retrieve wafer/test records for a specific lot_id directly from PostgreSQL."""
    conditions = ["status = 'processed'", "lot_id ILIKE :bid"]
    params: Dict[str, Any] = {"bid": f"%{batch_id.strip()}%"}
    if program.strip():
        conditions.append("program ILIKE :prog")
        params["prog"] = f"%{program.strip()}%"

    where_sql = " AND ".join(conditions)
    try:
        db.execute(text("SET TRANSACTION READ ONLY"))
        rows = db.execute(
            text(
                f"""
                SELECT
                    id, filename, product_name, lot_id, wafer_id, program,
                    probecard, mp_tester, data_type, stage, temperature,
                    die_count, pass_count, fail_count, yield_rate,
                    test_date, osat_name
                FROM lots
                WHERE {where_sql}
                ORDER BY test_date DESC NULLS LAST, id DESC
                LIMIT 200
                """
            ),
            params,
        ).mappings().all()
        return {
            "ok": True,
            "source": "postgresql",
            "count": len(rows),
            "rows": [{k: _serialize_value(v) for k, v in dict(r).items()} for r in rows],
        }
    finally:
        db.rollback()


@router.get("/chip-info")
def get_db_chip_info(
    chip: str = Query(..., description="Chip or product keyword"),
    db: Session = Depends(get_db),
):
    """Retrieve product programs, factories, and latest test dates from PostgreSQL."""
    kw = f"%{chip.strip()}%"
    try:
        db.execute(text("SET TRANSACTION READ ONLY"))
        rows = db.execute(
            text(
                """
                SELECT
                    product_name,
                    program,
                    data_type,
                    osat_name,
                    COUNT(*) AS wafer_count,
                    COUNT(DISTINCT lot_id) AS lot_count,
                    MAX(test_date) AS latest_test_date
                FROM lots
                WHERE status = 'processed'
                  AND (product_name ILIKE :kw OR program ILIKE :kw)
                GROUP BY product_name, program, data_type, osat_name
                ORDER BY latest_test_date DESC NULLS LAST
                LIMIT 100
                """
            ),
            {"kw": kw},
        ).mappings().all()
        return {
            "ok": True,
            "source": "postgresql",
            "chip": chip.strip(),
            "count": len(rows),
            "rows": [{k: _serialize_value(v) for k, v in dict(r).items()} for r in rows],
        }
    finally:
        db.rollback()


@router.get("/pgs-bundle/{upload_id}")
def get_pgs_check_bundle(
    upload_id: int,
    db: Session = Depends(get_db),
):
    """Return full PGS metadata, Param table, Summary table, C++ source, and Datasheet specs for AI program check."""
    import json
    import os
    from app.models.pgs_upload import PgsUpload
    from app.models.datasheet_spec import Datasheet, DatasheetParameter, ParameterMapping
    from app.api.routes.programs import (
        _cached_cpp_path,
        _cache_program_files,
        _decode_pgs_bytes,
        _archive_base_name,
    )

    rec = db.query(PgsUpload).filter(PgsUpload.id == upload_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"PGS upload id={upload_id} not found")

    params: List[Any] = []
    if rec.parsed_params:
        try:
            params = json.loads(rec.parsed_params)
        except Exception:
            params = []

    summary: List[Any] = []
    if rec.parsed_summary:
        try:
            summary = json.loads(rec.parsed_summary)
        except Exception:
            summary = []

    cpp_content = ""
    cpp_rel_path = ""
    cpp_error = None
    try:
        cpp_path = _cached_cpp_path(rec.filename)
        if not os.path.exists(cpp_path):
            if not rec.storage_path or not os.path.exists(rec.storage_path):
                raise FileNotFoundError("Uploaded PGS archive file not found on disk")
            _cache_program_files(rec.storage_path, rec.filename)
        if not os.path.exists(cpp_path):
            raise FileNotFoundError("Program archive does not contain source/test.cpp")
        with open(cpp_path, "rb") as fp:
            cpp_content = _decode_pgs_bytes(fp.read())
        cpp_rel_path = f"{_archive_base_name(rec.filename)}/source/test.cpp"
    except Exception as exc:
        cpp_error = str(exc)

    datasheet_payload = None
    if rec.product_name:
        ds = db.query(Datasheet).filter(Datasheet.product_name == rec.product_name).first()
        if ds:
            ds_params = (
                db.query(DatasheetParameter)
                .filter(DatasheetParameter.datasheet_id == ds.id)
                .order_by(DatasheetParameter.id.asc())
                .all()
            )
            mappings = (
                db.query(ParameterMapping)
                .filter(ParameterMapping.product_name == rec.product_name)
                .all()
            )
            map_by_sym: Dict[str, List[Dict[str, Any]]] = {}
            for m in mappings:
                map_by_sym.setdefault(m.datasheet_symbol, []).append({
                    "ate_symbol": m.ate_symbol,
                    "ate_function": m.ate_function,
                })
            datasheet_payload = {
                "product_name": ds.product_name,
                "filename": ds.filename,
                "revision": ds.revision,
                "parameters": [
                    {
                        "symbol": dp.symbol,
                        "parameter_name": dp.parameter_name,
                        "condition": dp.condition,
                        "min_val": dp.min_val,
                        "typ_val": dp.typ_val,
                        "max_val": dp.max_val,
                        "unit": dp.unit,
                        "mappings": map_by_sym.get(dp.symbol, []),
                    }
                    for dp in ds_params
                ],
            }

    return {
        "ok": True,
        "meta": {
            "id": rec.id,
            "product_name": rec.product_name or "",
            "program_version": rec.program_version or "",
            "filename": rec.filename or "",
            "pgs_version": rec.pgs_version,
            "parse_status": rec.parse_status or "",
            "remark": rec.remark or "",
            "datasheet_filename": rec.datasheet_filename or "",
        },
        "params_count": len(params),
        "params": params,
        "summary_count": len(summary),
        "summary": summary,
        "has_cpp": bool(cpp_content),
        "cpp_path": cpp_rel_path,
        "cpp_content": cpp_content,
        "cpp_error": cpp_error,
        "datasheet": datasheet_payload,
    }
