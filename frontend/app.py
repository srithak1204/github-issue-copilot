
import os
import re
from urllib.parse import urlparse

import pandas as pd
import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

API_URL = os.getenv(
    "API_BASE_URL",
    "https://github-issue-copilot.onrender.com"
).rstrip("/")


# --------------------------------------------------
# Streamlit page configuration
# --------------------------------------------------

st.set_page_config(
    page_title="GitHub Issue Copilot",
    page_icon="🤖",
    layout="wide"
)

st.title("🤖 GitHub Issue Copilot")
st.write(
    "Retrieve GitHub issues, analyse them using Gemini, "
    "and manage AI-generated responses."
)


# --------------------------------------------------
# Session state initialization
# --------------------------------------------------

if "issues" not in st.session_state:
    st.session_state.issues = []

if "owner" not in st.session_state:
    st.session_state.owner = ""

if "repo" not in st.session_state:
    st.session_state.repo = ""

if "saved_analyses" not in st.session_state:
    st.session_state.saved_analyses = {}

if "feedback_summary" not in st.session_state:
    st.session_state.feedback_summary = {
        "total_feedback": 0, "positive_feedback": 0,
        "negative_feedback": 0, "usefulness_percentage": 0.0
    }
if "similar_issues" not in st.session_state:
    st.session_state.similar_issues = {}

# --------------------------------------------------
# Helper function: Extract owner and repository
# --------------------------------------------------

def extract_repo_details(repo_url):
    """Accept a GitHub repository URL and return its owner/repository pair."""
    try:
        parsed = urlparse(repo_url.strip())
        if parsed.scheme not in {"http", "https"} or parsed.netloc.lower() not in {"github.com", "www.github.com"}:
            return None, None
        parts = [part for part in parsed.path.strip("/").split("/") if part]
        if len(parts) != 2:
            return None, None
        owner, repo = parts
        repo = repo.removesuffix(".git")
        if not re.fullmatch(r"[A-Za-z0-9-]+", owner):
            return None, None
        if not re.fullmatch(r"[A-Za-z0-9._-]+", repo):
            return None, None
        return owner, repo
    except (TypeError, ValueError):
        return None, None



def api_error_message(response):
    """Convert backend HTTP errors into user-friendly messages."""

    status = response.status_code

    try:
        payload = response.json()
        detail = payload.get("detail") if isinstance(payload, dict) else None
    except ValueError:
        detail = None

    if status == 400:
        return detail or "Invalid request. Check the repository details."

    if status == 401:
        return "Authentication failed. Check the configured credentials."

    if status == 403:
        return detail or "Access to this resource is forbidden."

    if status == 404:
        return detail or "The requested repository or issue was not found."

    if status == 429:
        return detail or "A rate limit was reached. Please try again later."

    if status == 502:
        return detail or "An external service returned an error."

    if status == 503:
        return detail or "The backend or database is temporarily unavailable."

    if status == 504:
        return detail or "The request timed out. Please try again."

    if isinstance(detail, str) and detail.strip():
        return detail

    return f"The backend request failed (HTTP {status})."


def show_request_error(action, error):
    """Display a safe, readable message for request failures."""

    if isinstance(error, requests.exceptions.Timeout):
        st.error(f"{action} timed out. Please try again.")

    elif isinstance(error, requests.exceptions.ConnectionError):
        st.error(
            "Cannot connect to the FastAPI backend. "
            "Make sure the backend server is running."
        )

    elif isinstance(error, requests.exceptions.HTTPError):
        response = error.response

        if response is not None:
            st.error(f"{action} failed: {api_error_message(response)}")
        else:
            st.error(f"{action} failed because of an HTTP error.")

    elif isinstance(error, requests.exceptions.RequestException):
        st.error(f"{action} failed because of a network error.")

    else:
        st.error(f"{action} failed due to an unexpected error.")




# --------------------------------------------------
# Helper function: Retrieve saved analysis
# --------------------------------------------------


def get_saved_analysis(owner, repo, issue_number):

    url = (
        f"{API_URL}/analysis/"
        f"{owner}/{repo}/{issue_number}"
    )

    try:
        response = requests.get(url, timeout=30)

        # No saved analysis exists for this issue.
        if response.status_code == 404:
            return None

        response.raise_for_status()

        data = response.json()

        if not isinstance(data, dict):
            raise ValueError("Unexpected analysis response format.")

        return data.get("analysis", data)

    except requests.exceptions.RequestException as error:
        show_request_error(
            f"Retrieving saved analysis for issue #{issue_number}",
            error
        )
        raise

    except ValueError:
        st.error(
            f"The backend returned invalid analysis data "
            f"for issue #{issue_number}."
        )
        raise


# --------------------------------------------------
# Helper function: Fetch GitHub issues
# --------------------------------------------------


def fetch_issues(owner, repo):

    url = f"{API_URL}/issues"

    try:
        response = requests.get(
            url,
            params={
                "owner": owner,
                "repo": repo
            },
            timeout=60
        )

        response.raise_for_status()

        data = response.json()

        if not isinstance(data, dict) or not isinstance(
            data.get("issues"), list
        ):
            st.error("The backend returned an unexpected issue-list format.")
            return False

        issues = data["issues"]

        # Validate the issue records before using them.
        if not all(
            isinstance(issue, dict) and "number" in issue
            for issue in issues
        ):
            st.error("The backend returned invalid issue records.")
            return False

        saved_analyses = {}

        # Retrieve saved analyses from PostgreSQL.
        for issue in issues:

            issue_number = issue["number"]

            analysis = get_saved_analysis(
                owner,
                repo,
                issue_number
            )

            if analysis:
                saved_analyses[issue_number] = analysis

        # Update session state only after successful retrieval.
        st.session_state.issues = issues
        st.session_state.owner = owner
        st.session_state.repo = repo
        st.session_state.saved_analyses = saved_analyses
        fetch_feedback_summary(owner, repo)

        if not issues:
            st.info("This repository currently has no open issues.")

        return True

    except requests.exceptions.RequestException as error:
        show_request_error("Retrieving GitHub issues", error)
        return False

    except ValueError:
        st.error("The backend returned invalid JSON data.")
        return False



# --------------------------------------------------
# Helper function: Analyse an issue
# --------------------------------------------------


def analyse_selected_issue(owner, repo, issue_number):

    url = f"{API_URL}/analyze"

    try:
        response = requests.post(
            url,
            json={
                "owner": owner,
                "repo": repo,
                "issue_number": issue_number
            },
            timeout=180
        )

        response.raise_for_status()

        data = response.json()

        if not isinstance(data, dict):
            st.error("The backend returned an invalid analysis response.")
            return False

        analysis = data.get("analysis", data)

        required_fields = [
            "summary",
            "category",
            "priority",
            "troubleshooting_steps",
            "suggested_response"
        ]

        if not all(field in analysis for field in required_fields):
            st.error("The AI analysis response is incomplete.")
            return False

        st.session_state.saved_analyses[issue_number] = analysis
        st.session_state.last_analyzed_issue = (
            owner,
            repo,
            issue_number
        )

        return True

    except requests.exceptions.RequestException as error:
        show_request_error("Issue analysis", error)
        return False

    except ValueError:
        st.error("The backend returned invalid analysis data.")
        return False



# --------------------------------------------------
# Helper function: Save edited suggested response
# --------------------------------------------------


def save_edited_response(owner, repo, issue_number, edited_response):

    url = (
        f"{API_URL}/analysis/"
        f"{owner}/{repo}/{issue_number}/response"
    )

    if not edited_response or not edited_response.strip():
        st.warning("Suggested response cannot be empty.")
        return False

    try:
        response = requests.put(
            url,
            json={
                "edited_response": edited_response
            },
            timeout=30
        )

        response.raise_for_status()

        if issue_number in st.session_state.saved_analyses:

            st.session_state.saved_analyses[issue_number][
                "suggested_response"
            ] = edited_response
            # Saving a changed draft clears any previous approval.
            st.session_state.saved_analyses[issue_number][
                "approval_status"
            ] = "pending"
            st.session_state.saved_analyses[issue_number][
                "approved_response"
            ] = None

        return True

    except requests.exceptions.RequestException as error:
        show_request_error("Saving the edited response", error)
        return False

    except ValueError:
        st.error("The backend returned an unexpected response.")
        return False
# --------------------------------------------------
# Helper function: Find similar issues
# --------------------------------------------------

def fetch_similar_issues(owner, repo, issue_number):

    url = (
        f"{API_URL}/duplicates/"
        f"{owner}/{repo}/{issue_number}"
    )

    try:
        response = requests.get(
            url,
            timeout=60
        )

        response.raise_for_status()

        data = response.json()

        if not isinstance(data, dict):
            st.error("The backend returned an invalid duplicate detection response.")
            return None

        return data

    except requests.exceptions.RequestException as error:
        show_request_error("Duplicate issue detection", error)
        return None

    except ValueError:
        st.error("The backend returned invalid JSON data.")
        return None
    
    
def submit_response_review(
    owner,
    repo,
    issue_number,
    decision,
    edited_response
):
    """Submit an approval or rejection decision for an AI response."""

    if not edited_response or not edited_response.strip():
        st.error("Response cannot be empty.")
        return False

    url = (
        f"{API_URL}/analysis/{owner}/{repo}/"
        f"{issue_number}/approval"
    )

    payload = {
        "decision": decision,
        "edited_response": edited_response
    }

    try:
        response = requests.post(
            url,
            json=payload,
            timeout=30
        )

        response.raise_for_status()

        return True

    except requests.exceptions.RequestException as e:
        st.error(f"Failed to submit response review: {e}")
        return False
# --------------------------------------------------
# Phase 7.2: Submit feedback and retrieve usefulness metrics
# --------------------------------------------------

def submit_analysis_feedback(owner, repo, issue_number, rating, comment=""):
    url = f"{API_URL}/analysis/{owner}/{repo}/{issue_number}/feedback"
    try:
        response = requests.post(
            url, json={"rating": rating, "comment": comment}, timeout=30
        )
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as error:
        show_request_error("Submitting analysis feedback", error)
        return None
    except ValueError:
        st.error("The backend returned an unexpected feedback response.")
        return None


def fetch_feedback_summary(owner, repo):
    url = f"{API_URL}/feedback/summary/{owner}/{repo}"
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict):
            st.session_state.feedback_summary = data
            return data
    except requests.exceptions.RequestException as error:
        show_request_error("Retrieving feedback metrics", error)
    except ValueError:
        st.error("The backend returned invalid feedback metrics.")
    return st.session_state.feedback_summary


# --------------------------------------------------
# Phase 7.3: Gemini API usage tracking
# --------------------------------------------------

def fetch_api_usage_summary():

    url = f"{API_URL}/usage/summary"

    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()

        data = response.json()

        return data if isinstance(data, dict) else {}

    except requests.exceptions.RequestException as error:
        show_request_error("Retrieving API usage summary", error)
        return {}

    except ValueError:
        st.error("The backend returned invalid API usage data.")
        return {}


def fetch_api_usage_logs(limit=50):

    url = f"{API_URL}/usage/logs"

    try:
        response = requests.get(
            url,
            params={"limit": limit},
            timeout=30
        )

        response.raise_for_status()

        data = response.json()

        if isinstance(data, dict):
            return data.get("logs", [])

        return []

    except requests.exceptions.RequestException as error:
        show_request_error("Retrieving API usage logs", error)
        return []

    except ValueError:
        st.error("The backend returned invalid API usage logs.")
        return []

# --------------------------------------------------
# Sidebar: Repository input
# --------------------------------------------------

st.sidebar.header("GitHub Repository")

repo_url = st.sidebar.text_input(
    "Enter GitHub repository URL",
    placeholder="https://github.com/owner/repository"
)

if st.sidebar.button("Fetch Issues", type="primary"):

    owner, repo = extract_repo_details(repo_url)

    if not owner or not repo:

        st.sidebar.error("Please enter a valid GitHub repository URL.")

    else:

        with st.spinner("Fetching GitHub issues and saved analyses..."):

            success = fetch_issues(owner, repo)

        if success:

            st.sidebar.success("Issues retrieved successfully!")

            st.rerun()


# --------------------------------------------------
# Dashboard
# --------------------------------------------------

if st.session_state.issues:

    issues = st.session_state.issues

    owner = st.session_state.owner
    repo = st.session_state.repo

    # --------------------------------------------------
    # Dashboard metrics
    # --------------------------------------------------

    total_issues = len(issues)

    analyzed_issues = len(st.session_state.saved_analyses)

    pending_issues = total_issues - analyzed_issues

    col1, col2, col3 = st.columns(3)

    col1.metric("Total Issues", total_issues)

    col2.metric("Analysed Issues", analyzed_issues)

    col3.metric("Pending Issues", pending_issues)

    feedback_summary = fetch_feedback_summary(owner, repo)
    # --------------------------------------------------
    # Phase 7.3: Gemini API Usage Dashboard
    # --------------------------------------------------

    st.divider()

    st.subheader("Gemini API Usage")

    usage_summary = fetch_api_usage_summary()

    usage_col1, usage_col2, usage_col3 = st.columns(3)

    usage_col1.metric(
        "Total API Calls",
        usage_summary.get("total_calls", 0)
    )

    usage_col2.metric(
        "Successful Calls",
        usage_summary.get("successful_calls", 0)
    )

    usage_col3.metric(
        "Failed Calls",
        usage_summary.get("failed_calls", 0)
    )

    token_col1, token_col2, token_col3 = st.columns(3)

    token_col1.metric(
        "Total Tokens",
        f"{usage_summary.get('total_tokens', 0):,}"
    )

    token_col2.metric(
        "Input Tokens",
        f"{usage_summary.get('input_tokens', 0):,}"
    )

    token_col3.metric(
        "Output Tokens",
        f"{usage_summary.get('output_tokens', 0):,}"
    )

    st.metric(
        "Average API Latency",
        f"{usage_summary.get('average_latency_ms', 0)} ms"
    )

    # Recent API request history
    with st.expander("View Recent Gemini API Requests"):

        usage_logs = fetch_api_usage_logs(limit=50)

        if usage_logs:

            usage_df = pd.DataFrame(usage_logs)

            display_columns = [
                "created_at",
                "model_name",
                "status",
                "attempt_number",
                "latency_ms",
                "input_tokens",
                "output_tokens",
                "total_tokens",
                "http_status_code"
            ]

            available_columns = [
                column for column in display_columns
                if column in usage_df.columns
            ]

            st.dataframe(
                usage_df[available_columns],
                use_container_width=True,
                hide_index=True
            )

            failures = usage_df[
                usage_df["status"] == "failure"
            ]

            if not failures.empty:

                st.markdown("#### Failed API Requests")

                for _, row in failures.iterrows():

                    with st.expander(
                        f"{row.get('model_name')} — "
                        f"{row.get('error_type') or 'API error'}"
                    ):

                        st.write(
                            row.get("error_message")
                            or "No error details available."
                        )

        else:

            st.info(
                "No Gemini API usage records found yet. "
                "Analyse an issue to generate the first record."
            )
    
    st.markdown("#### AI Analysis Feedback")
    fb1, fb2, fb3, fb4 = st.columns(4)
    fb1.metric("Total Feedback", feedback_summary.get("total_feedback", 0))
    fb2.metric("Thumbs Up", feedback_summary.get("positive_feedback", 0))
    fb3.metric("Thumbs Down", feedback_summary.get("negative_feedback", 0))
    fb4.metric("Usefulness", f"{feedback_summary.get('usefulness_percentage', 0)}%")

    st.divider()

    # --------------------------------------------------
    # Prepare issue DataFrame
    # --------------------------------------------------

    issue_data = []

    for issue in issues:

        issue_number = issue["number"]

        analysis = st.session_state.saved_analyses.get(
            issue_number
        )

        issue_data.append({

            "Issue Number": issue_number,

            "Title": issue.get("title", ""),

            "Labels": ", ".join(issue.get("labels", [])),

            "Category": (
                analysis.get("category", "Not analysed")
                if analysis else "Not analysed"
            ),

            "Priority": (
                analysis.get("priority", "Not analysed")
                if analysis else "Not analysed"
            ),

            "Status": (
                "Analysed" if analysis else "Pending"
            ),

            "URL": issue.get("url", "")

        })

    df = pd.DataFrame(issue_data)

    # --------------------------------------------------
    # Filters
    # --------------------------------------------------

    st.subheader("GitHub Issues")

    filter_col1, filter_col2 = st.columns(2)

    with filter_col1:

        categories = sorted(
            df["Category"].dropna().unique().tolist()
        )

        selected_categories = st.multiselect(
            "Filter by Category",
            options=categories,
            default=categories
        )

    with filter_col2:

        priorities = sorted(
            df["Priority"].dropna().unique().tolist()
        )

        selected_priorities = st.multiselect(
            "Filter by Priority",
            options=priorities,
            default=priorities
        )

    filtered_df = df[
        df["Category"].isin(selected_categories)
        & df["Priority"].isin(selected_priorities)
    ]

    st.dataframe(
        filtered_df.drop(columns=["URL"]),
        use_container_width=True,
        hide_index=True
    )

    st.divider()

    # --------------------------------------------------
    # Select an issue
    # --------------------------------------------------

    st.subheader("Analyse Individual Issue")

    if not filtered_df.empty:

        issue_numbers = filtered_df["Issue Number"].tolist()

        selected_issue = st.selectbox(
            "Select an issue",
            options=issue_numbers,
            format_func=lambda number: (
                f"#{number} - "
                f"{next(
                    issue['title']
                    for issue in issues
                    if issue['number'] == number
                )}"
            )
        )

        selected_issue_data = next(
            issue
            for issue in issues
            if issue["number"] == selected_issue
        )

        st.markdown(
            f"**Issue #{selected_issue}: "
            f"{selected_issue_data.get('title', '')}**"
        )

        issue_url = selected_issue_data.get("url") or selected_issue_data.get("html_url")

        if issue_url:
            st.markdown(f"[Open GitHub Issue]({issue_url})")

        # --------------------------------------------------
        # Display issue description
        # --------------------------------------------------

        with st.expander("View Issue Description"):

            st.write(
                selected_issue_data.get("description")
                or "No description provided."
            )


        
        # --------------------------------------------------
        # Analyse button - Check PostgreSQL cache first
        # --------------------------------------------------

        # --------------------------------------------------
        # Analyse button - Check PostgreSQL cache first
        # --------------------------------------------------

        analysis = st.session_state.saved_analyses.get(selected_issue)

        last_analyzed = st.session_state.get(
            "last_analyzed_issue"
        )

        if analysis:

            if last_analyzed == (owner, repo, selected_issue):
                st.success("New analysis generated successfully!")

            else:
               st.success("Existing analysis found! Loaded from PostgreSQL.")

        else:

            if st.button(
               "Analyse Issue",
                type="primary",
                key=f"analyse_{selected_issue}"
            ):

                with st.spinner("Gemini is analysing the issue..."):

                    success = analyse_selected_issue(
                        owner,
                        repo,
                        selected_issue
                   )

                if success:
                    st.rerun()
        # --------------------------------------------------
        # Duplicate Issue Detection
        # --------------------------------------------------

        st.divider()

        st.subheader("🔍 Duplicate Issue Detection")

        st.write(
            "Check whether other issues in this repository "
            "describe a similar problem."
        )

        if st.button(
            "Find Similar Issues",
            key=f"duplicates_{selected_issue}"
        ):

            with st.spinner("Comparing issue descriptions..."):

                duplicate_data = fetch_similar_issues(
                    owner,
                    repo,
                    selected_issue
                )

            if duplicate_data is not None:

                st.session_state.similar_issues[
                    selected_issue
                ] = duplicate_data

        # Display previously retrieved results.
        duplicate_data = st.session_state.similar_issues.get(
            selected_issue
        )

        if duplicate_data is not None:

            similar_issues = duplicate_data.get(
                "similar_issues",
                []
            )

            st.metric(
                "Potential Duplicate Issues",
                duplicate_data.get("duplicate_count", 0)
            )

            st.caption(
                "Issues are ranked by textual similarity. "
                "A high score does not guarantee that two issues are duplicates."
            )

            if similar_issues:

                for similar_issue in similar_issues:

                    issue_number = similar_issue.get(
                        "issue_number"
                    )

                    title = similar_issue.get(
                        "title",
                        "Untitled issue"
                    )

                    score = similar_issue.get(
                        "similarity_score",
                        0
                    )

                    github_url = similar_issue.get("url")

                    if not github_url:
                        github_url = (
                            f"https://github.com/{owner}/{repo}"
                            f"/issues/{issue_number}"
                        )

                    with st.container(border=True):

                        st.markdown(
                            f"**Issue #{issue_number}: {title}**"
                        )

                        st.progress(
                            min(max(float(score) / 100, 0), 1)
                        )

                        st.write(
                            f"Similarity: **{score:.2f}%**"
                        )

                        st.markdown(
                            f"[Open this GitHub issue]({github_url})"
                        )

            else:

                st.success(
                    "No potentially similar issues were found."
                )

        # --------------------------------------------------
        # Display saved analysis
        # --------------------------------------------------

        analysis = st.session_state.saved_analyses.get(
            selected_issue
        )

        if analysis:

            st.divider()

            st.subheader("AI Analysis")

            col1, col2 = st.columns(2)

            with col1:

                st.markdown("**Category**")

                st.info(
                    analysis.get("category", "Not available")
                )

            with col2:

                st.markdown("**Priority**")

                st.info(
                    analysis.get("priority", "Not available")
                )

            # Summary
            st.markdown("### Summary")

            st.write(
                analysis.get("summary", "Not available")
            )

            # Troubleshooting steps
            st.markdown("### Troubleshooting Steps")

            troubleshooting_steps = analysis.get(
                "troubleshooting_steps",
                []
            )

            if isinstance(troubleshooting_steps, list):

                for index, step in enumerate(
                    troubleshooting_steps,
                    start=1
                ):

                    st.write(f"{index}. {step}")

            else:

                st.write(troubleshooting_steps)

            # --------------------------------------------------
            # Suggested response editor
            # --------------------------------------------------

            st.markdown("### Suggested Response")

            st.caption(
                "This is a draft only. Edit it, save it, then explicitly approve or reject it. "
                "GitHub Issue Copilot does not post comments or responses to GitHub."
            )

            approval_status = analysis.get("approval_status", "pending")
            status_label = approval_status.replace("_", " ").title()

            if approval_status == "approved":
                st.success(f"Approval status: {status_label}")
                st.caption("The approved response is saved in PostgreSQL.")
            elif approval_status == "rejected":
                st.error(f"Approval status: {status_label}")
            else:
                st.warning(f"Approval status: {status_label}")

            suggested_response = analysis.get(
                "suggested_response",
                ""
            )

            edited_response = st.text_area(
                "Edit suggested response",
                value=suggested_response,
                height=200,
                key=(
                    f"response_{owner}_{repo}_{selected_issue}"
                )
            )

            if st.button(
                "Save Edited Response",
                type="primary",
                key=f"save_response_{selected_issue}"
            ):

                if not edited_response.strip():

                    st.warning(
                        "Suggested response cannot be empty."
                    )

                else:

                    with st.spinner("Saving response to PostgreSQL..."):

                        success = save_edited_response(
                            owner,
                            repo,
                            selected_issue,
                            edited_response
                        )

                    if success:

                        st.success(
                            "Edited response saved successfully!"
                        )

                        st.rerun()

            # Explicit human decision. The text currently in the editor is what gets reviewed.
            approve_col, reject_col = st.columns(2)

            with approve_col:
                if st.button(
                    "Approve Response",
                    type="primary",
                    key=f"approve_response_{selected_issue}"
                ):
                    with st.spinner("Saving approval decision..."):
                        success = submit_response_review(
                            owner, repo, selected_issue,
                            "approved", edited_response
                        )
                    if success:
                        st.rerun()

            with reject_col:
                if st.button(
                    "Reject Response",
                    key=f"reject_response_{selected_issue}"
                ):
                    with st.spinner("Saving rejection decision..."):
                        success = submit_response_review(
                            owner, repo, selected_issue,
                            "rejected", edited_response
                        )
                    if success:
                        st.rerun()

            # Display the audit trail for this analysis.
            approval_history = analysis.get("approval_history", [])
            with st.expander("View Approval History"):
                if approval_history:
                    for item in approval_history:
                        timestamp = item.get("created_at", "")
                        st.markdown(
                            f"**{item.get('action', '').title()}** — {timestamp}"
                        )
                        st.write(item.get("response_text", ""))
                        st.divider()
                else:
                    st.caption("No approval or rejection decisions have been recorded yet.")

            # --------------------------------------------------
            # Phase 7.2: Analysis usefulness feedback
            # --------------------------------------------------
            st.divider()
            st.subheader("Was this AI analysis useful?")
            current_feedback = analysis.get("feedback") or {}
            current_rating = current_feedback.get("rating")
            if current_rating == "positive":
                st.success("Your current feedback: 👍 Helpful")
            elif current_rating == "negative":
                st.warning("Your current feedback: 👎 Not helpful")
            else:
                st.caption("No feedback submitted for this analysis yet.")

            feedback_comment = st.text_area(
                "Optional feedback comment",
                value=current_feedback.get("comment") or "",
                max_chars=2000,
                height=100,
                key=f"feedback_comment_{owner}_{repo}_{selected_issue}"
            )
            positive_col, negative_col = st.columns(2)
            with positive_col:
                if st.button("👍 Helpful", key=f"feedback_up_{selected_issue}"):
                    with st.spinner("Saving feedback..."):
                        feedback_result = submit_analysis_feedback(
                            owner, repo, selected_issue, "positive", feedback_comment
                        )
                    if feedback_result:
                        refreshed = get_saved_analysis(owner, repo, selected_issue)
                        if refreshed:
                            st.session_state.saved_analyses[selected_issue] = refreshed
                        fetch_feedback_summary(owner, repo)
                        st.success("Thanks! Your positive feedback was saved.")
                        st.rerun()
            with negative_col:
                if st.button("👎 Not Helpful", key=f"feedback_down_{selected_issue}"):
                    with st.spinner("Saving feedback..."):
                        feedback_result = submit_analysis_feedback(
                            owner, repo, selected_issue, "negative", feedback_comment
                        )
                    if feedback_result:
                        refreshed = get_saved_analysis(owner, repo, selected_issue)
                        if refreshed:
                            st.session_state.saved_analyses[selected_issue] = refreshed
                        fetch_feedback_summary(owner, repo)
                        st.success("Thanks! Your feedback was saved.")
                        st.rerun()

        else:

            st.info(
                "This issue has not been analysed yet. "
                "Click 'Analyse Issue' to generate an AI analysis."
            )

    else:

        st.warning(
            "No issues match the selected filters."
        )

else:

    st.info(
        "Enter a GitHub repository URL in the sidebar "
        "and click 'Fetch Issues' to get started."
    )
     

