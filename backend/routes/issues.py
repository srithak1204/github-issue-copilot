
import logging
import requests

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from database.connection import get_db
from database.crud import save_github_issues
from services.github_service import (
    get_github_issues,
    GitHubResponseError
)

router = APIRouter()
logger = logging.getLogger(__name__)


def get_github_error_message(error):

    response = error.response

    if response is None:
        return "GitHub returned an unknown HTTP error."

    status = response.status_code

    try:
        response_data = response.json()

        if isinstance(response_data, dict):
            github_message = response_data.get(
                "message",
                "No additional details provided."
            )
        else:
            github_message = "Unexpected GitHub error response."

    except ValueError:
        github_message = "GitHub returned an unreadable error response."

    if status == 401:
        return "GitHub authentication failed. Check your GITHUB_TOKEN."

    if status == 403:

        remaining = response.headers.get("X-RateLimit-Remaining")
        reset = response.headers.get("X-RateLimit-Reset")

        if remaining == "0":
            return (
                "GitHub API rate limit exceeded. "
                f"Rate limit reset timestamp: {reset}."
            )

        return f"GitHub access forbidden: {github_message}"

    if status == 404:
        return (
            "Repository not found or inaccessible. "
            "Check the owner, repository name, and permissions."
        )

    return f"GitHub API error ({status}): {github_message}"


@router.get("/issues")
def retrieve_issues(
    owner: str,
    repo: str,
    db: Session = Depends(get_db)
):

    try:

        issues = get_github_issues(owner, repo)

        database_result = save_github_issues(
            db,
            owner,
            repo,
            issues
        )

        return {
            "message": "GitHub issues retrieved and saved successfully",
            "owner": owner,
            "repository": repo,
            "total_issues": len(issues),
            "database": database_result,
            "issues": issues
        }

    except ValueError as error:

        raise HTTPException(
            status_code=400,
            detail=str(error)
        ) from error

    except GitHubResponseError as error:

        logger.exception("Invalid response received from GitHub")

        raise HTTPException(
            status_code=502,
            detail=str(error)
        ) from error

    except requests.exceptions.HTTPError as error:

        logger.exception("GitHub HTTP error")

        response = error.response
        github_status = response.status_code if response is not None else 502

        if github_status == 404:
            api_status = 404

        elif github_status == 403:
            remaining = (
                response.headers.get("X-RateLimit-Remaining")
                if response is not None
                else None
            )
            api_status = 429 if remaining == "0" else 403

        elif github_status >= 500:
            api_status = 502

        else:
            api_status = 502

        raise HTTPException(
            status_code=api_status,
            detail=get_github_error_message(error)
        ) from error

    except requests.exceptions.Timeout as error:

        logger.exception("GitHub request timed out")

        raise HTTPException(
            status_code=504,
            detail="GitHub request timed out. Please try again."
        ) from error

    except requests.exceptions.ConnectionError as error:

        logger.exception("GitHub connection failed")

        raise HTTPException(
            status_code=503,
            detail="Unable to connect to GitHub."
        ) from error

    except requests.exceptions.RequestException as error:

        logger.exception("GitHub request failed")

        raise HTTPException(
            status_code=502,
            detail="GitHub request failed."
        ) from error

    except SQLAlchemyError as error:

        db.rollback()

        logger.exception("PostgreSQL database error")

        raise HTTPException(
            status_code=503,
            detail="Database operation failed. Please try again."
        ) from error

    except Exception as error:

        db.rollback()

        logger.exception("Unexpected issue retrieval error")

        raise HTTPException(
            status_code=500,
            detail="An unexpected error occurred while retrieving issues."
        ) from error
