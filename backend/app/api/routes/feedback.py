from datetime import datetime, timezone
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.feedback_issue import FeedbackComment, FeedbackIssue
from app.models.user import User
from app.schemas.feedback import (
    FeedbackCommentCreate,
    FeedbackCommentResponse,
    FeedbackIssueCreate,
    FeedbackIssueDetailResponse,
    FeedbackIssueListResponse,
    FeedbackIssueResponse,
    FeedbackIssueUpdate,
    FeedbackStatusUpdate,
)

router = APIRouter(prefix="/feedback", tags=["feedback"])


def _utc_now_naive() -> datetime:
    """Return current UTC timestamp without tzinfo to match PostgreSQL naive columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _serialize_issue(issue: FeedbackIssue, comment_count: int = 0) -> FeedbackIssueResponse:
    return FeedbackIssueResponse(
        id=issue.id,
        title=issue.title,
        content=issue.content,
        category=issue.category,
        status=issue.status,
        author_id=issue.author_id,
        author_username=issue.author_username,
        author_role=issue.author_role,
        fixed_by_username=issue.fixed_by_username,
        fixed_at=issue.fixed_at,
        fixed_note=issue.fixed_note,
        comment_count=comment_count,
        created_at=issue.created_at,
        updated_at=issue.updated_at,
    )


@router.get("", response_model=FeedbackIssueListResponse)
def list_issues(
    status: str = Query("all", pattern="^(all|open|fixed)$"),
    category: Optional[str] = Query(None, pattern="^(bug|feature|question|other)$"),
    q: Optional[str] = Query(None),
    mine: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all feedback issues with GitHub-style filtering and status counts."""
    base_query = db.query(FeedbackIssue)

    if category:
        base_query = base_query.filter(FeedbackIssue.category == category)

    if mine:
        base_query = base_query.filter(FeedbackIssue.author_id == current_user.id)

    keyword = (q or "").strip()
    if keyword:
        like_pattern = f"%{keyword}%"
        conditions = [
            FeedbackIssue.title.ilike(like_pattern),
            FeedbackIssue.content.ilike(like_pattern),
            FeedbackIssue.author_username.ilike(like_pattern),
            FeedbackIssue.fixed_note.ilike(like_pattern),
        ]
        id_token = keyword[1:] if keyword.startswith("#") else keyword
        if id_token.isdigit():
            conditions.append(FeedbackIssue.id == int(id_token))
        base_query = base_query.filter(or_(*conditions))

    open_count = base_query.filter(FeedbackIssue.status == "open").count()
    fixed_count = base_query.filter(FeedbackIssue.status == "fixed").count()

    filtered_query = base_query
    if status != "all":
        filtered_query = filtered_query.filter(FeedbackIssue.status == status)

    issues = (
        filtered_query
        .order_by(FeedbackIssue.created_at.desc(), FeedbackIssue.id.desc())
        .all()
    )

    comment_counts: Dict[int, int] = {}
    if issues:
        issue_ids = [item.id for item in issues]
        rows = (
            db.query(FeedbackComment.issue_id, func.count(FeedbackComment.id))
            .filter(FeedbackComment.issue_id.in_(issue_ids))
            .group_by(FeedbackComment.issue_id)
            .all()
        )
        comment_counts = {issue_id: count for issue_id, count in rows}

    return FeedbackIssueListResponse(
        items=[_serialize_issue(item, comment_counts.get(item.id, 0)) for item in issues],
        total=len(issues),
        open_count=open_count,
        fixed_count=fixed_count,
    )


@router.post("", response_model=FeedbackIssueResponse)
def create_issue(
    body: FeedbackIssueCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a new feedback issue."""
    title = body.title.strip()
    content = body.content.strip()
    if not title or not content:
        raise HTTPException(status_code=400, detail="Title and content cannot be empty")

    now = _utc_now_naive()
    issue = FeedbackIssue(
        title=title,
        content=content,
        category=body.category,
        status="open",
        author_id=current_user.id,
        author_username=current_user.username,
        author_role=current_user.role or "user",
        created_at=now,
        updated_at=now,
    )
    db.add(issue)
    db.commit()
    db.refresh(issue)
    return _serialize_issue(issue, 0)


@router.get("/{issue_id}", response_model=FeedbackIssueDetailResponse)
def get_issue_detail(
    issue_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get a single feedback issue together with its threaded comments."""
    issue = db.query(FeedbackIssue).filter(FeedbackIssue.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="Feedback issue not found")

    comments = (
        db.query(FeedbackComment)
        .filter(FeedbackComment.issue_id == issue_id)
        .order_by(FeedbackComment.created_at.asc(), FeedbackComment.id.asc())
        .all()
    )
    base = _serialize_issue(issue, len(comments))
    return FeedbackIssueDetailResponse(
        **base.model_dump(),
        comments=[FeedbackCommentResponse.model_validate(c) for c in comments],
    )


@router.put("/{issue_id}", response_model=FeedbackIssueResponse)
def update_issue(
    issue_id: int,
    body: FeedbackIssueUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Edit an existing feedback issue (author or admin only)."""
    issue = db.query(FeedbackIssue).filter(FeedbackIssue.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="Feedback issue not found")

    if issue.author_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Permission denied to edit this issue")

    if body.title is not None:
        title = body.title.strip()
        if not title:
            raise HTTPException(status_code=400, detail="Title cannot be empty")
        issue.title = title

    if body.content is not None:
        content = body.content.strip()
        if not content:
            raise HTTPException(status_code=400, detail="Content cannot be empty")
        issue.content = content

    if body.category is not None:
        issue.category = body.category

    issue.updated_at = _utc_now_naive()
    db.commit()
    db.refresh(issue)

    comment_count = (
        db.query(func.count(FeedbackComment.id))
        .filter(FeedbackComment.issue_id == issue.id)
        .scalar()
        or 0
    )
    return _serialize_issue(issue, comment_count)


@router.patch("/{issue_id}/status", response_model=FeedbackIssueResponse)
def update_issue_status(
    issue_id: int,
    body: FeedbackStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Mark a feedback issue as fixed or reopen it (admin only)."""
    issue = db.query(FeedbackIssue).filter(FeedbackIssue.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="Feedback issue not found")

    now = _utc_now_naive()
    if body.status == "fixed":
        issue.status = "fixed"
        issue.fixed_by_id = current_user.id
        issue.fixed_by_username = current_user.username
        issue.fixed_at = now
        note = (body.fixed_note or "").strip()
        issue.fixed_note = note if note else None
    else:
        issue.status = "open"
        issue.fixed_by_id = None
        issue.fixed_by_username = None
        issue.fixed_at = None
        issue.fixed_note = None

    issue.updated_at = now
    db.commit()
    db.refresh(issue)

    comment_count = (
        db.query(func.count(FeedbackComment.id))
        .filter(FeedbackComment.issue_id == issue.id)
        .scalar()
        or 0
    )
    return _serialize_issue(issue, comment_count)


@router.delete("/{issue_id}")
def delete_issue(
    issue_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a feedback issue and its comments (author or admin only)."""
    issue = db.query(FeedbackIssue).filter(FeedbackIssue.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="Feedback issue not found")

    if issue.author_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Permission denied to delete this issue")

    db.delete(issue)
    db.commit()
    return {"message": "Feedback issue deleted"}


@router.post("/{issue_id}/comments", response_model=FeedbackCommentResponse)
def create_comment(
    issue_id: int,
    body: FeedbackCommentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Add a reply comment to a feedback issue."""
    issue = db.query(FeedbackIssue).filter(FeedbackIssue.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="Feedback issue not found")

    content = body.content.strip()
    if not content:
        raise HTTPException(status_code=400, detail="Comment content cannot be empty")

    now = _utc_now_naive()
    comment = FeedbackComment(
        issue_id=issue_id,
        author_id=current_user.id,
        author_username=current_user.username,
        author_role=current_user.role or "user",
        content=content,
        created_at=now,
    )
    issue.updated_at = now
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return FeedbackCommentResponse.model_validate(comment)


@router.delete("/comments/{comment_id}")
def delete_comment(
    comment_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a comment (comment author or admin only)."""
    comment = db.query(FeedbackComment).filter(FeedbackComment.id == comment_id).first()
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")

    if comment.author_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Permission denied to delete this comment")

    db.delete(comment)
    db.commit()
    return {"message": "Comment deleted"}
