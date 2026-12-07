from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.sql import func
from app.core.database import Base


class FeedbackIssue(Base):
    """User feedback and issue tracking record."""
    __tablename__ = "feedback_issues"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    content = Column(Text, nullable=False)
    category = Column(String(32), nullable=False, default="bug", index=True)  # bug, feature, question, other
    status = Column(String(20), nullable=False, default="open", index=True)   # open, fixed

    author_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    author_username = Column(String(100), nullable=False)
    author_role = Column(String(20), nullable=False, default="user")

    fixed_by_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    fixed_by_username = Column(String(100), nullable=True)
    fixed_at = Column(DateTime, nullable=True)
    fixed_note = Column(String(500), nullable=True)

    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)


class FeedbackComment(Base):
    """Threaded discussion comment under a feedback issue."""
    __tablename__ = "feedback_comments"

    id = Column(Integer, primary_key=True, index=True)
    issue_id = Column(Integer, ForeignKey("feedback_issues.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    author_username = Column(String(100), nullable=False)
    author_role = Column(String(20), nullable=False, default="user")
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
