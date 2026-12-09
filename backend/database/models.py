
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    ForeignKey,
    DateTime,
    UniqueConstraint,
    func,
    Float
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from database.connection import Base


class GitHubIssue(Base):

    __tablename__ = "github_issues"

    __table_args__ = (
        UniqueConstraint(
            "owner",
            "repo",
            "issue_number",
            name="unique_github_issue"
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    owner = Column(String(100), nullable=False)
    repo = Column(String(100), nullable=False)

    issue_number = Column(Integer, nullable=False)

    title = Column(Text, nullable=False)
    body = Column(Text)

    state = Column(String(20))

    labels = Column(JSONB)

    html_url = Column(Text)

    author = Column(String(100))

    created_at = Column(DateTime(timezone=True))

    updated_at = Column(DateTime(timezone=True))

    analyses = relationship(
        "IssueAnalysis",
        back_populates="issue",
        cascade="all, delete-orphan"
    )


class IssueAnalysis(Base):

    __tablename__ = "issue_analyses"

    id = Column(Integer, primary_key=True, index=True)

    issue_id = Column(
        Integer,
        ForeignKey("github_issues.id"),
        nullable=False
    )

    summary = Column(Text)

    category = Column(String(100))

    priority = Column(String(50))

    troubleshooting_steps = Column(JSONB)

    suggested_response = Column(Text)

    # Human review state. Editing a draft does not approve it.
    approval_status = Column(String(20), nullable=False, server_default="pending")

    # Populated only when a reviewer approves a response.
    approved_response = Column(Text, nullable=True)

    model = Column(String(100))

    content_hash = Column(String(64), nullable=False)

    analyzed_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    issue = relationship(
        "GitHubIssue",
        back_populates="analyses"
    )

    feedback = relationship(
        "AnalysisFeedback",
        back_populates="analysis",
        cascade="all, delete-orphan",
        uselist=False
    )

    approval_history = relationship(
        "ApprovalHistory",
        back_populates="analysis",
        cascade="all, delete-orphan",
        order_by="ApprovalHistory.created_at"
    )

    __table_args__ = (
        UniqueConstraint(
            "issue_id",
            "content_hash",
            name="unique_issue_analysis"
        ),
    )



class ApprovalHistory(Base):
    """Audit trail of every approve/reject decision for an AI response."""

    __tablename__ = "approval_history"

    id = Column(Integer, primary_key=True, index=True)

    analysis_id = Column(
        Integer,
        ForeignKey("issue_analyses.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    action = Column(String(20), nullable=False)
    response_text = Column(Text, nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    analysis = relationship(
        "IssueAnalysis",
        back_populates="approval_history"
    )


class AnalysisFeedback(Base):
    """One current usefulness rating per saved issue analysis."""

    __tablename__ = "analysis_feedback"

    id = Column(Integer, primary_key=True, index=True)
    analysis_id = Column(
        Integer,
        ForeignKey("issue_analyses.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True
    )
    rating = Column(String(20), nullable=False)  # positive or negative
    comment = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    analysis = relationship("IssueAnalysis", back_populates="feedback")
    
class APIUsageLog(Base):
    """Stores details of every Gemini API attempt."""

    __tablename__ = "api_usage_logs"

    id = Column(Integer, primary_key=True, index=True)

    provider = Column(String(50), nullable=False, default="Gemini")

    model_name = Column(String(100), nullable=False)

    operation = Column(String(100), nullable=False, default="issue_analysis")

    status = Column(String(20), nullable=False)
    # success or failure

    attempt_number = Column(Integer, nullable=False, default=1)

    latency_ms = Column(Float, nullable=True)

    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    total_tokens = Column(Integer, nullable=True)

    http_status_code = Column(Integer, nullable=True)

    error_type = Column(String(200), nullable=True)
    error_message = Column(Text, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )
