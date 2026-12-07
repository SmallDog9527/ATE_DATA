from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field

IssueCategory = Literal["bug", "feature", "question", "other"]
IssueStatus = Literal["open", "fixed"]


class FeedbackIssueCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1, max_length=10000)
    category: IssueCategory = "bug"


class FeedbackIssueUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    content: Optional[str] = Field(None, min_length=1, max_length=10000)
    category: Optional[IssueCategory] = None


class FeedbackStatusUpdate(BaseModel):
    status: IssueStatus
    fixed_note: Optional[str] = Field(None, max_length=500)


class FeedbackCommentCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=5000)


class FeedbackCommentResponse(BaseModel):
    id: int
    issue_id: int
    author_id: Optional[int] = None
    author_username: str
    author_role: str
    content: str
    created_at: datetime

    class Config:
        from_attributes = True


class FeedbackIssueResponse(BaseModel):
    id: int
    title: str
    content: str
    category: str
    status: str
    author_id: Optional[int] = None
    author_username: str
    author_role: str
    fixed_by_username: Optional[str] = None
    fixed_at: Optional[datetime] = None
    fixed_note: Optional[str] = None
    comment_count: int = 0
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class FeedbackIssueDetailResponse(FeedbackIssueResponse):
    comments: List[FeedbackCommentResponse] = []


class FeedbackIssueListResponse(BaseModel):
    items: List[FeedbackIssueResponse]
    total: int
    open_count: int
    fixed_count: int
