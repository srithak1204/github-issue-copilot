
import os
import logging
import requests

logger = logging.getLogger(__name__)

GITHUB_API_BASE = "https://api.github.com"


class GitHubResponseError(Exception):
    """Raised when GitHub returns an unexpected response."""
    pass


def get_github_issues(owner, repo):

    owner = owner.strip()
    repo = repo.strip()

    if not owner or not repo:
        raise ValueError("GitHub owner and repository are required.")

    if (
        len(owner) > 100
        or len(repo) > 100
        or "/" in owner
        or "/" in repo
        or any(char.isspace() for char in owner + repo)
    ):
        raise ValueError("Invalid GitHub owner or repository name.")

    url = f"{GITHUB_API_BASE}/repos/{owner}/{repo}/issues"

    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }

    token = os.getenv("GITHUB_TOKEN")

    if token:
        headers["Authorization"] = f"Bearer {token}"

    params = {
        "state": "open",
        "per_page": 100,
        "page": 1
    }

    filtered_issues = []

    while True:

        try:
            response = requests.get(
                url,
                headers=headers,
                params=params,
                timeout=(5, 20)
            )

            response.raise_for_status()

            try:
                issues = response.json()
            except requests.exceptions.JSONDecodeError as error:
                raise GitHubResponseError(
                    "GitHub returned invalid JSON."
                ) from error

            if not isinstance(issues, list):
                raise GitHubResponseError(
                    "Unexpected response format from GitHub."
                )

            if not issues:
                break

            for issue in issues:

                if not isinstance(issue, dict):
                    logger.warning("Skipping malformed GitHub issue.")
                    continue

                # Exclude pull requests
                if "pull_request" in issue:
                    continue

                # Validate required fields
                required_fields = [
                    "number",
                    "title",
                    "state",
                    "html_url",
                    "created_at"
                ]

                if not all(field in issue for field in required_fields):
                    logger.warning(
                        "Skipping issue with missing required fields."
                    )
                    continue

                labels = issue.get("labels") or []

                if not isinstance(labels, list):
                    labels = []

                user = issue.get("user") or {}

                filtered_issues.append({
                    "number": issue["number"],
                    "title": issue["title"],
                    "body": issue.get("body"),
                    "state": issue["state"],
                    "labels": [
                        label.get("name")
                        for label in labels
                        if isinstance(label, dict) and label.get("name")
                    ],
                    "html_url": issue["html_url"],
                    "created_at": issue["created_at"],
                    "user": user.get("login", "unknown")
                    if isinstance(user, dict)
                    else "unknown"
                })

            params["page"] += 1

        except requests.exceptions.RequestException:
            logger.exception(
                "Failed to retrieve issues from %s/%s",
                owner,
                repo
            )
            raise

    return filtered_issues
