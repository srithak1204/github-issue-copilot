from datetime import datetime
import hashlib

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database.models import (
    GitHubIssue,
    IssueAnalysis,
    ApprovalHistory,
    AnalysisFeedback,
    APIUsageLog
)



def parse_datetime(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def save_github_issues(db: Session, owner: str, repo: str, issues):
    """Insert new repository issues and update records already in PostgreSQL."""
    records = issues.to_dict(orient="records") if hasattr(issues, "to_dict") else issues
    saved_count = updated_count = 0
    try:
        for item in records:
            number = item.get("issue_number", item.get("number"))
            if number is None:
                continue
            user = item.get("user") or {}
            author = user.get("login") if isinstance(user, dict) else user
            raw_labels = item.get("labels") or []
            labels = [
                label.get("name", "") if isinstance(label, dict) else label
                for label in raw_labels
            ] if isinstance(raw_labels, list) else []
            values = {
                "owner": owner,
                "repo": repo,
                "issue_number": int(number),
                "title": item.get("title") or "",
                "body": item.get("body", item.get("description")),
                "state": item.get("state"),
                "labels": labels,
                "html_url": item.get("html_url") or item.get("url"),
                "author": author,
                "created_at": parse_datetime(item.get("created_at")),
                "updated_at": parse_datetime(item.get("updated_at")),
            }
            existing = db.query(GitHubIssue).filter_by(
                owner=owner, repo=repo, issue_number=int(number)
            ).first()
            if existing:
                for key, value in values.items():
                    setattr(existing, key, value)
                updated_count += 1
            else:
                db.add(GitHubIssue(**values))
                saved_count += 1
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"new_issues": saved_count, "updated_issues": updated_count}


def _analysis_dict(analysis):
    if hasattr(analysis, "model_dump"):
        return analysis.model_dump()
    if hasattr(analysis, "dict"):
        return analysis.dict()
    if isinstance(analysis, dict):
        return analysis
    raise ValueError("The AI analysis has an unsupported data format.")


def save_issue_analysis(db: Session, owner: str, repo: str, issue_number: int,
                        analysis, model_name="Gemini"):
    issue = db.query(GitHubIssue).filter_by(
        owner=owner, repo=repo, issue_number=issue_number
    ).first()
    if issue is None:
        raise ValueError("GitHub issue not found. Save the issue before its analysis.")

    data = _analysis_dict(analysis)
    required = {
        "summary", "category", "priority",
        "troubleshooting_steps", "suggested_response"
    }
    missing = required.difference(data)
    if missing:
        raise ValueError(f"AI analysis is missing required fields: {', '.join(sorted(missing))}")

    content = f"{issue.title or ''}\n{issue.body or ''}"
    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    existing = db.query(IssueAnalysis).filter_by(
        issue_id=issue.id, content_hash=content_hash
    ).first()
    if existing:
        return {
            "saved": False,
            "analysis_id": existing.id,
            "message": "Analysis already exists for this issue content.",
        }

    record = IssueAnalysis(
        issue_id=issue.id,
        summary=data["summary"],
        category=data["category"],
        priority=data["priority"],
        troubleshooting_steps=data["troubleshooting_steps"],
        suggested_response=data["suggested_response"],
        model=model_name,
        content_hash=content_hash,
    )
    try:
        db.add(record)
        db.commit()
        db.refresh(record)
        return {"saved": True, "analysis_id": record.id,
                "message": "AI analysis saved successfully."}
    except IntegrityError:
        db.rollback()
        existing = db.query(IssueAnalysis).filter_by(
            issue_id=issue.id, content_hash=content_hash
        ).first()
        if existing:
            return {"saved": False, "analysis_id": existing.id,
                    "message": "Analysis already exists for this issue content."}
        raise
    except Exception:
        db.rollback()
        raise


def update_suggested_response(db: Session, owner: str, repo: str,
                              issue_number: int, edited_response: str):
    issue = db.query(GitHubIssue).filter_by(
        owner=owner, repo=repo, issue_number=issue_number
    ).first()
    if issue is None:
        raise ValueError("GitHub issue not found.")
    analysis = db.query(IssueAnalysis).filter_by(issue_id=issue.id).order_by(
        IssueAnalysis.id.desc()
    ).first()
    if analysis is None:
        raise ValueError("Analysis not found.")
    analysis.suggested_response = edited_response.strip()
    # Any edit invalidates a previous approval; the new draft must be reviewed.
    analysis.approval_status = "pending"
    analysis.approved_response = None
    try:
        db.commit()
        db.refresh(analysis)
        return {"success": True, "issue_number": issue_number,
                "message": "Suggested response updated successfully."}
    except Exception:
        db.rollback()
        raise



def record_response_approval(
    db: Session,
    owner: str,
    repo: str,
    issue_number: int,
    decision: str,
    edited_response: str
):
    """Save the reviewed response and append an immutable approval decision."""
    if decision not in {"approved", "rejected"}:
        raise ValueError("Decision must be 'approved' or 'rejected'.")

    response_text = (edited_response or "").strip()
    if not response_text:
        raise ValueError("The response cannot be empty.")

    issue = db.query(GitHubIssue).filter_by(
        owner=owner, repo=repo, issue_number=issue_number
    ).first()
    if issue is None:
        raise ValueError("GitHub issue not found.")

    analysis = db.query(IssueAnalysis).filter_by(
        issue_id=issue.id
    ).order_by(IssueAnalysis.id.desc()).first()
    if analysis is None:
        raise ValueError("Analysis not found.")

    try:
        
        analysis.suggested_response = response_text
        analysis.approval_status = decision
        analysis.approved_response = (
            response_text if decision == "approved" else None
        )

        history = ApprovalHistory(
            analysis_id=analysis.id,
            action=decision,
            response_text=response_text
        )
        db.add(history)
        db.commit()
        db.refresh(history)
        db.refresh(analysis)

        return {
            "success": True,
            "issue_number": issue_number,
            "analysis_id": analysis.id,
            "approval_status": analysis.approval_status,
            "history_id": history.id,
            "message": (
                "Response approved and saved."
                if decision == "approved"
                else "Response rejected and saved."
            )
        }
    except Exception:
        db.rollback()
        raise


# --------------------------------------------------
# Phase 7.2: Save and retrieve analysis feedback
# --------------------------------------------------

def save_analysis_feedback(
    db: Session, owner: str, repo: str, issue_number: int,
    rating: str, comment: str | None = None
):
    """Create or update the single current feedback record for an analysis."""
    if rating not in {"positive", "negative"}:
        raise ValueError("Rating must be 'positive' or 'negative'.")

    issue = db.query(GitHubIssue).filter_by(
        owner=owner, repo=repo, issue_number=issue_number
    ).first()
    if issue is None:
        raise ValueError("GitHub issue not found.")

    analysis = db.query(IssueAnalysis).filter_by(
        issue_id=issue.id
    ).order_by(IssueAnalysis.id.desc()).first()
    if analysis is None:
        raise ValueError("Analysis not found. Analyse the issue before submitting feedback.")

    feedback = db.query(AnalysisFeedback).filter_by(analysis_id=analysis.id).first()
    if feedback is None:
        feedback = AnalysisFeedback(analysis_id=analysis.id, rating=rating, comment=(comment or "").strip() or None)
        db.add(feedback)
        action = "created"
    else:
        feedback.rating = rating
        feedback.comment = (comment or "").strip() or None
        action = "updated"

    try:
        db.commit()
        db.refresh(feedback)
        return {
            "success": True,
            "feedback_id": feedback.id,
            "analysis_id": analysis.id,
            "rating": feedback.rating,
            "comment": feedback.comment,
            "message": f"Feedback {action} successfully."
        }
    except Exception:
        db.rollback()
        raise


def get_repository_feedback_summary(db: Session, owner: str, repo: str):
    """Return usefulness counts for all saved analyses in one repository."""
    rows = (
        db.query(AnalysisFeedback.rating)
        .join(IssueAnalysis, AnalysisFeedback.analysis_id == IssueAnalysis.id)
        .join(GitHubIssue, IssueAnalysis.issue_id == GitHubIssue.id)
        .filter(GitHubIssue.owner == owner, GitHubIssue.repo == repo)
        .all()
    )
    positive = sum(1 for (rating,) in rows if rating == "positive")
    negative = sum(1 for (rating,) in rows if rating == "negative")
    total = positive + negative
    usefulness = round((positive / total) * 100, 1) if total else 0.0
    return {
        "owner": owner,
        "repo": repo,
        "total_feedback": total,
        "positive_feedback": positive,
        "negative_feedback": negative,
        "usefulness_percentage": usefulness
    }

def create_api_usage_log(
    db: Session,
    model_name: str,
    status: str,
    attempt_number: int,
    latency_ms=None,
    input_tokens=None,
    output_tokens=None,
    total_tokens=None,
    http_status_code=None,
    error_type=None,
    error_message=None
):
    """Save one Gemini API attempt to PostgreSQL."""

    record = APIUsageLog(
        provider="Gemini",
        model_name=model_name,
        operation="issue_analysis",
        status=status,
        attempt_number=attempt_number,
        latency_ms=latency_ms,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        http_status_code=http_status_code,
        error_type=error_type,
        error_message=error_message
    )

    try:
        db.add(record)
        db.commit()
        db.refresh(record)

        return record

    except Exception:
        db.rollback()
        raise


def get_api_usage_summary(db: Session):
    """Return overall Gemini API usage statistics."""

    from sqlalchemy import func

    total_calls = db.query(APIUsageLog).count()

    successful_calls = db.query(APIUsageLog).filter(
        APIUsageLog.status == "success"
    ).count()

    failed_calls = db.query(APIUsageLog).filter(
        APIUsageLog.status == "failure"
    ).count()

    total_tokens = db.query(
        func.coalesce(func.sum(APIUsageLog.total_tokens), 0)
    ).scalar()

    input_tokens = db.query(
        func.coalesce(func.sum(APIUsageLog.input_tokens), 0)
    ).scalar()

    output_tokens = db.query(
        func.coalesce(func.sum(APIUsageLog.output_tokens), 0)
    ).scalar()

    average_latency = db.query(
        func.avg(APIUsageLog.latency_ms)
    ).scalar()

    return {
        "total_calls": total_calls,
        "successful_calls": successful_calls,
        "failed_calls": failed_calls,
        "total_tokens": int(total_tokens or 0),
        "input_tokens": int(input_tokens or 0),
        "output_tokens": int(output_tokens or 0),
        "average_latency_ms": round(average_latency or 0, 2)
    }


def get_recent_api_usage_logs(db: Session, limit: int = 50):
    """Retrieve the most recent Gemini API attempts."""

    records = (
        db.query(APIUsageLog)
        .order_by(APIUsageLog.created_at.desc())
        .limit(limit)
        .all()
    )

    return [
        {
            "id": item.id,
            "provider": item.provider,
            "model_name": item.model_name,
            "operation": item.operation,
            "status": item.status,
            "attempt_number": item.attempt_number,
            "latency_ms": item.latency_ms,
            "input_tokens": item.input_tokens,
            "output_tokens": item.output_tokens,
            "total_tokens": item.total_tokens,
            "http_status_code": item.http_status_code,
            "error_type": item.error_type,
            "error_message": item.error_message,
            "created_at": (
                item.created_at.isoformat()
                if item.created_at else None
            )
        }
        for item in records
    ]