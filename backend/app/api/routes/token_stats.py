"""Admin API routes for ChipAgent multi-user and multi-model token analytics and session history."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.models.user import User
from app.services.token_stats_service import (
    build_overview_payload,
    export_overview_csv,
    list_conversations,
    load_conversation_detail,
)

router = APIRouter(prefix="/token-stats", tags=["token-stats"])


@router.get("/overview")
def get_token_stats_overview(
    granularity: str = Query("day", description="Aggregation granularity: hour, day, week, month"),
    recent_days: Optional[int] = Query(None, ge=1, le=3650, description="Optional trailing days filter"),
    user_key: Optional[str] = Query(None, description="Filter by user_key or 'all'"),
    provider: Optional[str] = Query(None, description="Filter by provider or 'all'"),
    model: Optional[str] = Query(None, description="Filter by model or 'all'"),
    tz_offset_minutes: int = Query(480, ge=-720, le=840, description="Timezone offset in minutes from UTC"),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    return build_overview_payload(
        db=db,
        granularity=granularity,
        recent_days=recent_days,
        user_key=user_key,
        provider=provider,
        model=model,
        tz_offset_minutes=tz_offset_minutes,
    )


@router.get("/conversations")
def get_token_stats_conversations(
    search: str = Query("", description="Search keyword for title, user, session id, or model"),
    user_key: Optional[str] = Query(None, description="Filter by user_key or 'all'"),
    provider: Optional[str] = Query(None, description="Filter by provider or 'all'"),
    model: Optional[str] = Query(None, description="Filter by model or 'all'"),
    only_with_tokens: bool = Query(False, description="Only return conversations with recorded token steps"),
    sort_by: str = Query("time_desc", description="Sort order: time_desc, time_asc, tokens_desc, grand_desc"),
    tz_offset_minutes: int = Query(480, ge=-720, le=840),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    return list_conversations(
        db=db,
        search=search,
        user_key=user_key,
        provider=provider,
        model=model,
        only_with_tokens=only_with_tokens,
        sort_by=sort_by,
        tz_offset_minutes=tz_offset_minutes,
    )


@router.get("/conversations/{session_id}")
def get_token_stats_conversation_detail(
    session_id: str,
    tz_offset_minutes: int = Query(480, ge=-720, le=840),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    detail = load_conversation_detail(db=db, session_id=session_id, tz_offset_minutes=tz_offset_minutes)
    if detail is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return detail


@router.get("/export")
def export_token_stats_csv(
    export_type: str = Query("buckets", description="Export table: buckets, users, models"),
    granularity: str = Query("day"),
    recent_days: Optional[int] = Query(None, ge=1, le=3650),
    user_key: Optional[str] = Query(None),
    provider: Optional[str] = Query(None),
    model: Optional[str] = Query(None),
    tz_offset_minutes: int = Query(480, ge=-720, le=840),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
):
    overview = build_overview_payload(
        db=db,
        granularity=granularity,
        recent_days=recent_days,
        user_key=user_key,
        provider=provider,
        model=model,
        tz_offset_minutes=tz_offset_minutes,
    )
    csv_text = export_overview_csv(overview, export_type=export_type)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"token_stats_{export_type}_{granularity}_{ts}.csv"
    return StreamingResponse(
        iter([csv_text.encode("utf-8")]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
