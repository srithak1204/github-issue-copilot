
import csv
import json
from pathlib import Path


# Store CSV in the main project directory
CSV_FILE = (
    Path(__file__).resolve().parents[2]
    / "analysis_results.csv"
)

FIELDNAMES = [
    "issue_number",
    "owner",
    "repo",
    "summary",
    "category",
    "priority",
    "troubleshooting_steps",
    "suggested_response"
]


def get_analysis(owner, repo, issue_number):
    """
    Retrieve an existing analysis using:
    owner + repository + issue number.
    """

    if not CSV_FILE.exists():
        return None

    with open(
        CSV_FILE,
        "r",
        newline="",
        encoding="utf-8"
    ) as file:

        reader = csv.DictReader(file)

        for row in reader:

            if (
                row["owner"] == owner
                and row["repo"] == repo
                and int(row["issue_number"]) == issue_number
            ):

                row["issue_number"] = int(
                    row["issue_number"]
                )

                row["troubleshooting_steps"] = json.loads(
                    row["troubleshooting_steps"]
                )

                return row

    return None


def analysis_exists(owner, repo, issue_number):
    """
    Check whether an analysis already exists.
    """

    return get_analysis(
        owner,
        repo,
        issue_number
    ) is not None


def save_analysis(issue_number, owner, repo, analysis):
    """
    Save or update an issue analysis.

    Existing records are updated instead of
    creating duplicate CSV rows.
    """

    rows = []

    if CSV_FILE.exists():

        with open(
            CSV_FILE,
            "r",
            newline="",
            encoding="utf-8"
        ) as file:

            reader = csv.DictReader(file)
            rows = list(reader)

    new_record = {
        "issue_number": issue_number,
        "owner": owner,
        "repo": repo,
        "summary": analysis.summary,
        "category": analysis.category,
        "priority": analysis.priority,
        "troubleshooting_steps": json.dumps(
            analysis.troubleshooting_steps
        ),
        "suggested_response": analysis.suggested_response
    }

    # Identify an existing record
    updated = False

    for index, row in enumerate(rows):

        if (
            row["owner"] == owner
            and row["repo"] == repo
            and int(row["issue_number"]) == issue_number
        ):

            rows[index] = new_record
            updated = True
            break

    # Insert a new record if it doesn't exist
    if not updated:
        rows.append(new_record)

    # Write updated records to CSV
    with open(
        CSV_FILE,
        "w",
        newline="",
        encoding="utf-8"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=FIELDNAMES
        )

        writer.writeheader()
        writer.writerows(rows)
