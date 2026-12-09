
import logging
import hashlib
import requests

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from schemas import AnalyzeRequest, BatchAnalyzeRequest, ApprovalRequest, FeedbackRequest
from services.duplicate_service import find_similar_issues
from database.connection import get_db
from database.models import GitHubIssue, IssueAnalysis, ApprovalHistory, AnalysisFeedback
from database.crud import (
    save_github_issues,
    save_issue_analysis,
    update_suggested_response,
    record_response_approval,
    save_analysis_feedback,
    get_repository_feedback_summary,
    get_api_usage_summary,
    get_recent_api_usage_logs
)
from services.github_service import get_github_issues

from services.llm_service import (
    analyze_issue,
    GeminiQuotaExceeded,
    GeminiServiceError
)
from pydantic import BaseModel, Field


class UpdateResponseRequest(BaseModel):
    edited_response: str = Field(
        min_length=1,
        max_length=10000
    )


router = APIRouter()

logger = logging.getLogger(__name__)


# --------------------------------------------------
# Helper 1: Handle GitHub API errors
# --------------------------------------------------

def handle_github_error(error):

    if isinstance(error, requests.exceptions.HTTPError):

        status_code = (
            error.response.status_code
            if error.response is not None
            else 502
        )

        if status_code == 404:
            raise HTTPException(
                status_code=404,
                detail="GitHub repository not found."
            ) from error

        if status_code == 403:
            raise HTTPException(
                status_code=403,
                detail="GitHub API access forbidden or rate limit exceeded."
            ) from error

        raise HTTPException(
            status_code=502,
            detail="GitHub API returned an error."
        ) from error

    raise HTTPException(
        status_code=503,
        detail="Unable to connect to GitHub."
    ) from error


# --------------------------------------------------
# Helper 2: Convert AI analysis into a dictionary
# --------------------------------------------------

def analysis_to_dict(analysis):

    if hasattr(analysis, "model_dump"):
        return analysis.model_dump()

    if hasattr(analysis, "dict"):
        return analysis.dict()

    return analysis


# --------------------------------------------------
# Helper 3: Retrieve cached analysis from PostgreSQL
# --------------------------------------------------

def get_cached_analysis(
    db: Session,
    owner: str,
    repo: str,
    issue_number: int,
    issue_title: str,
    issue_body: str
):

    # Find the GitHub issue.
    issue = db.query(GitHubIssue).filter_by(
        owner=owner,
        repo=repo,
        issue_number=issue_number
    ).first()

    if issue is None:
        return None

    # Calculate the same content hash used when saving.
    content = (
        f"{issue_title or ''}\n{issue_body or ''}"
    )

    content_hash = hashlib.sha256(
        content.encode("utf-8")
    ).hexdigest()

    # Find analysis for this exact issue content.
    existing = db.query(IssueAnalysis).filter_by(
        issue_id=issue.id,
        content_hash=content_hash
    ).first()

    if existing is None:
        return None

    return {
        "summary": existing.summary,
        "category": existing.category,
        "priority": existing.priority,
        "troubleshooting_steps": existing.troubleshooting_steps,
        "suggested_response": existing.suggested_response,
        "approval_status": existing.approval_status or "pending",
        "approved_response": existing.approved_response,
        "approval_history": [
            {
                "id": item.id,
                "action": item.action,
                "response_text": item.response_text,
                "created_at": item.created_at
            }
            for item in db.query(ApprovalHistory).filter_by(
                analysis_id=existing.id
            ).order_by(ApprovalHistory.created_at.desc()).all()
        ],
        "feedback": (
            {"rating": existing.feedback.rating, "comment": existing.feedback.comment,
             "created_at": existing.feedback.created_at, "updated_at": existing.feedback.updated_at}
            if existing.feedback else None
        ),
        "analysis_id": existing.id,
        "model": existing.model,
        "analyzed_at": existing.analyzed_at
    }


# --------------------------------------------------
# 1. Analyse a single GitHub issue
# --------------------------------------------------

@router.post("/analyze")
def analyze_github_issue(
    request: AnalyzeRequest,
    db: Session = Depends(get_db)
):

    try:

        # Step 1: Retrieve GitHub issues.
        issues = get_github_issues(
            request.owner,
            request.repo
        )

        # Step 2: Store or update issues in PostgreSQL.
        save_github_issues(
            db,
            request.owner,
            request.repo,
            issues
        )

        # Step 3: Find the requested issue.
        issue = next(
            (
                item for item in issues
                if item["number"] == request.issue_number
            ),
            None
        )

        if issue is None:
            raise HTTPException(
                status_code=404,
                detail="Issue not found in the repository's open issues."
            )

        issue_body = issue.get("body") or ""

        # Step 4: Check PostgreSQL for existing analysis.
        existing = get_cached_analysis(
            db,
            request.owner,
            request.repo,
            request.issue_number,
            issue["title"],
            issue_body
        )

        if existing is not None:

            return {
                "message": "Returning cached analysis from PostgreSQL.",
                "issue_number": request.issue_number,
                "title": issue["title"],
                "analysis": existing
            }

        # Step 5: Analyse using Gemini.
        result = analyze_issue(
            issue["title"],
            issue_body or "No description provided.",
            db=db
        )

        # Step 6: Save Gemini analysis in PostgreSQL.
        database_result = save_issue_analysis(
            db=db,
            owner=request.owner,
            repo=request.repo,
            issue_number=request.issue_number,
            analysis=result
        )

        return {
            "message": "Issue analysed and saved successfully.",
            "issue_number": request.issue_number,
            "title": issue["title"],
            "database": database_result,
            "analysis": {
                **analysis_to_dict(result),
                "approval_status": "pending",
                "approved_response": None,
                "analysis_id": database_result.get("analysis_id")
            }
        }

    except HTTPException:
        raise

    except requests.exceptions.Timeout as error:
        raise HTTPException(status_code=504, detail="GitHub request timed out. Please try again.") from error

    except requests.exceptions.RequestException as error:
        handle_github_error(error)

    except GeminiQuotaExceeded as error:
        raise HTTPException(
            status_code=429,
            detail=str(error)
        ) from error

    except GeminiServiceError as error:
        raise HTTPException(
            status_code=502,
            detail=str(error)
        ) from error

    except SQLAlchemyError as error:
        db.rollback()
        logger.exception("Database error during issue analysis")
        raise HTTPException(status_code=503, detail="Unable to read or save analysis in PostgreSQL.") from error

    except Exception as error:
        logger.exception("Unexpected issue analysis error")

        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred during analysis."
        ) from error


# --------------------------------------------------
# 2. Analyse multiple GitHub issues
# --------------------------------------------------

@router.post("/analyze/batch")
def analyze_multiple_issues(
    request: BatchAnalyzeRequest,
    db: Session = Depends(get_db)
):

    # Remove duplicate issue numbers.
    issue_numbers = list(
        dict.fromkeys(request.issue_numbers)
    )

    try:

        # Step 1: Fetch GitHub issues only once.
        issues = get_github_issues(
            request.owner,
            request.repo
        )

        # Step 2: Store or update all issues in PostgreSQL.
        save_github_issues(
            db,
            request.owner,
            request.repo,
            issues
        )

        # Step 3: Create issue lookup dictionary.
        issue_map = {
            issue["number"]: issue
            for issue in issues
        }

        results = []

        for issue_number in issue_numbers:

            # Find the GitHub issue.
            issue = issue_map.get(issue_number)

            if issue is None:

                results.append({
                    "issue_number": issue_number,
                    "status": "not_found"
                })

                continue

            issue_body = issue.get("body") or ""

            # Step 4: Check PostgreSQL for existing analysis.
            existing = get_cached_analysis(
                db,
                request.owner,
                request.repo,
                issue_number,
                issue["title"],
                issue_body
            )

            if existing is not None:

                results.append({
                    "issue_number": issue_number,
                    "status": "cached",
                    "analysis": existing
                })

                continue

            # Step 5: Analyse using Gemini.
            try:

                analysis = analyze_issue(
                    issue["title"],
                    issue_body or "No description provided.",
                    db=db
                )

                # Step 6: Save analysis in PostgreSQL.
                database_result = save_issue_analysis(
                    db=db,
                    owner=request.owner,
                    repo=request.repo,
                    issue_number=issue_number,
                    analysis=analysis
                )

                results.append({
                    "issue_number": issue_number,
                    "status": "analyzed",
                    "database": database_result,
                    "analysis": analysis_to_dict(analysis)
                })

            except GeminiQuotaExceeded:

                results.append({
                    "issue_number": issue_number,
                    "status": "quota_exceeded"
                })

                # Stop processing further issues.
                break

            except GeminiServiceError as error:

                logger.warning(
                    "Gemini failed for issue %s: %s",
                    issue_number,
                    error
                )

                results.append({
                    "issue_number": issue_number,
                    "status": "failed",
                    "detail": str(error)
                })

        return {
            "owner": request.owner,
            "repo": request.repo,
            "requested": len(issue_numbers),
            "processed": len(results),
            "results": results
        }

    except requests.exceptions.Timeout as error:
        raise HTTPException(status_code=504, detail="GitHub request timed out. Please try again.") from error

    except requests.exceptions.RequestException as error:
        handle_github_error(error)

    except SQLAlchemyError as error:
        db.rollback()
        logger.exception("Database error during batch analysis")
        raise HTTPException(status_code=503, detail="Unable to read or save batch analysis in PostgreSQL.") from error

    except Exception as error:
        logger.exception("Unexpected batch analysis error")

        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred during batch analysis."
        ) from error


# --------------------------------------------------
# 3. Retrieve an existing analysis from PostgreSQL
# --------------------------------------------------

@router.get("/analysis/{owner}/{repo}/{issue_number}")
def retrieve_analysis(
    owner: str,
    repo: str,
    issue_number: int,
    db: Session = Depends(get_db)
):

    if issue_number <= 0:
        raise HTTPException(
            status_code=422,
            detail="Issue number must be positive."
        )

    # Find the GitHub issue.
    issue = db.query(GitHubIssue).filter_by(
        owner=owner,
        repo=repo,
        issue_number=issue_number
    ).first()

    if issue is None:
        raise HTTPException(
            status_code=404,
            detail="GitHub issue not found in database."
        )

    # Retrieve the latest saved analysis.
    result = db.query(IssueAnalysis).filter_by(
        issue_id=issue.id
    ).order_by(
        IssueAnalysis.id.desc()
    ).first()

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Analysis not found."
        )

    return {
        "issue_number": issue_number,
        "owner": owner,
        "repo": repo,
        "analysis": {
            "summary": result.summary,
            "category": result.category,
            "priority": result.priority,
            "troubleshooting_steps": result.troubleshooting_steps,
            "suggested_response": result.suggested_response,
            "approval_status": result.approval_status or "pending",
            "approved_response": result.approved_response,
            "approval_history": [
                {
                    "id": item.id,
                    "action": item.action,
                    "response_text": item.response_text,
                    "created_at": item.created_at
                }
                for item in db.query(ApprovalHistory).filter_by(
                    analysis_id=result.id
                ).order_by(ApprovalHistory.created_at.desc()).all()
            ],
            "feedback": (
                {"rating": result.feedback.rating, "comment": result.feedback.comment,
                 "created_at": result.feedback.created_at, "updated_at": result.feedback.updated_at}
                if result.feedback else None
            ),
            "analysis_id": result.id,
            "model": result.model,
            "analyzed_at": result.analyzed_at
        }
    }


# --------------------------------------------------
# 4. Update edited suggested response
# --------------------------------------------------



@router.put(
    "/analysis/{owner}/{repo}/{issue_number}/response"
)
def update_issue_response(
    owner: str,
    repo: str,
    issue_number: int,
    request: UpdateResponseRequest,
    db: Session = Depends(get_db)
):

    if issue_number <= 0:
        raise HTTPException(
            status_code=422,
            detail="Issue number must be positive."
        )

    try:

        result = update_suggested_response(
            db=db,
            owner=owner,
            repo=repo,
            issue_number=issue_number,
            edited_response=request.edited_response
        )

        return result

    except ValueError as error:

        raise HTTPException(
            status_code=404,
            detail=str(error)
        ) from error

    except Exception as error:

        logger.exception("Unable to update suggested response")

        raise HTTPException(
            status_code=500,
            detail="Unable to update suggested response."
        ) from error




# --------------------------------------------------
# 5. Approve or reject a suggested response
# --------------------------------------------------

@router.post("/analysis/{owner}/{repo}/{issue_number}/approval")
def review_issue_response(
    owner: str,
    repo: str,
    issue_number: int,
    request: ApprovalRequest,
    db: Session = Depends(get_db)
):
    if issue_number <= 0:
        raise HTTPException(
            status_code=422,
            detail="Issue number must be positive."
        )

    try:
        return record_response_approval(
            db=db,
            owner=owner,
            repo=repo,
            issue_number=issue_number,
            decision=request.decision,
            edited_response=request.edited_response
        )

    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error

    except SQLAlchemyError as error:
        db.rollback()
        logger.exception("Database error while recording response approval")
        raise HTTPException(
            status_code=503,
            detail="Unable to save the approval decision."
        ) from error

    except Exception as error:
        db.rollback()
        logger.exception("Unable to record response approval")
        raise HTTPException(
            status_code=500,
            detail="Unable to record the approval decision."
        ) from error


# Safety boundary: this backend intentionally has no GitHub comment/response-posting endpoint.
# AI-generated and edited suggested responses remain drafts until a future, separately approved feature is implemented.


# --------------------------------------------------
# 6. Submit or update feedback for an issue analysis
# --------------------------------------------------

@router.post("/analysis/{owner}/{repo}/{issue_number}/feedback")
def submit_issue_feedback(
    owner: str,
    repo: str,
    issue_number: int,
    request: FeedbackRequest,
    db: Session = Depends(get_db)
):
    if issue_number <= 0:
        raise HTTPException(status_code=422, detail="Issue number must be positive.")
    try:
        return save_analysis_feedback(
            db=db, owner=owner, repo=repo, issue_number=issue_number,
            rating=request.rating, comment=request.comment
        )
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except SQLAlchemyError as error:
        db.rollback()
        logger.exception("Database error while saving analysis feedback")
        raise HTTPException(status_code=503, detail="Unable to save feedback in PostgreSQL.") from error
    except Exception as error:
        db.rollback()
        logger.exception("Unexpected error while saving analysis feedback")
        raise HTTPException(status_code=500, detail="Unable to save analysis feedback.") from error


# --------------------------------------------------
# 7. Repository feedback usefulness metrics
# --------------------------------------------------

@router.get("/feedback/summary/{owner}/{repo}")
def retrieve_feedback_summary(
    owner: str,
    repo: str,
    db: Session = Depends(get_db)
):
    try:
        return get_repository_feedback_summary(db, owner, repo)
    except SQLAlchemyError as error:
        logger.exception("Unable to retrieve feedback summary")
        raise HTTPException(status_code=503, detail="Unable to retrieve feedback metrics.") from error

# --------------------------------------------------
# Phase 7.3: Gemini API usage tracking
# --------------------------------------------------

@router.get("/usage/summary")
def retrieve_api_usage_summary(
    db: Session = Depends(get_db)
):
    """Retrieve overall Gemini API usage statistics."""

    try:
        return get_api_usage_summary(db)

    except Exception as error:
        logger.exception("Unable to retrieve API usage summary.")

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve API usage statistics."
        )


@router.get("/usage/logs")
def retrieve_api_usage_logs(
    limit: int = 50,
    db: Session = Depends(get_db)
):
    """Retrieve recent Gemini API request logs."""

    if limit < 1 or limit > 500:
        raise HTTPException(
            status_code=400,
            detail="Limit must be between 1 and 500."
        )

    try:
        return {
            "logs": get_recent_api_usage_logs(db, limit)
        }

    except Exception:
        logger.exception("Unable to retrieve API usage logs.")

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve API usage logs."
        )
        

# --------------------------------------------------
# Duplicate Issue Detection
# --------------------------------------------------

@router.get("/duplicates/{owner}/{repo}/{issue_number}")
def detect_duplicate_issues(
    owner: str,
    repo: str,
    issue_number: int,
    db: Session = Depends(get_db)
):
    """
    Find potentially duplicate issues in a repository.
    """

    # Validate issue number.
    if issue_number <= 0:
        raise HTTPException(
            status_code=422,
            detail="Issue number must be positive."
        )

    # Retrieve the selected issue from PostgreSQL.
    target_issue = db.query(GitHubIssue).filter_by(
        owner=owner,
        repo=repo,
        issue_number=issue_number
    ).first()

    if target_issue is None:
        raise HTTPException(
            status_code=404,
            detail="Issue not found in PostgreSQL. Fetch repository issues first."
        )

    # Retrieve all issues from the same repository.
    repository_issues = db.query(GitHubIssue).filter_by(
        owner=owner,
        repo=repo
    ).all()

    # Convert SQLAlchemy objects into dictionaries.
    all_issues = [
        {
            "number": issue.issue_number,
            "title": issue.title,
            "description": issue.body,
            "html_url": issue.html_url
        }
        for issue in repository_issues
    ]

    target_issue_data = {
        "number": target_issue.issue_number,
        "title": target_issue.title,
        "description": target_issue.body
    }

    # Calculate similarity scores.
    similar_issues = find_similar_issues(
        target_issue=target_issue_data,
        all_issues=all_issues,
        threshold=0.30,
        max_results=5
    )

    return {
        "owner": owner,
        "repo": repo,
        "issue_number": issue_number,
        "total_issues_compared": len(all_issues) - 1,
        "duplicate_count": len(similar_issues),
        "similar_issues": similar_issues
    }
