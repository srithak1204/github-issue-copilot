
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def find_similar_issues(
    target_issue,
    all_issues,
    threshold=0.30,
    max_results=5
):
    """
    Compare one issue against other issues in the same repository.

    Returns potentially duplicate issues with similarity scores.
    """

    target_number = target_issue.get("number")
    target_title = target_issue.get("title") or ""
    target_description = (
        target_issue.get("description")
        or target_issue.get("body")
        or ""
    )

    target_text = f"{target_title} {target_description}".strip()

    if not target_text:
        return []

    candidate_issues = []
    documents = [target_text]

    for issue in all_issues:

        issue_number = issue.get(
            "number",
            issue.get("issue_number")
        )

        # Do not compare an issue with itself.
        if issue_number == target_number:
            continue

        title = issue.get("title") or ""
        description = (
            issue.get("description")
            or issue.get("body")
            or ""
        )

        issue_text = f"{title} {description}".strip()

        if not issue_text:
            continue

        candidate_issues.append(issue)
        documents.append(issue_text)

    if not candidate_issues:
        return []

    # Convert issue text into TF-IDF vectors.
    vectorizer = TfidfVectorizer(
        stop_words="english",
        ngram_range=(1, 2)
    )

    try:
        tfidf_matrix = vectorizer.fit_transform(documents)
    except ValueError:
        return []

    # Compare the target issue with every other issue.
    scores = cosine_similarity(
        tfidf_matrix[0:1],
        tfidf_matrix[1:]
    ).flatten()

    similar_issues = []

    for issue, score in zip(candidate_issues, scores):

        if score < threshold:
            continue

        similar_issues.append({
            "issue_number": issue.get(
                "number",
                issue.get("issue_number")
            ),
            "title": issue.get("title") or "Untitled issue",
            "similarity_score": round(float(score) * 100, 2),
            "url": (
                issue.get("html_url")
                or issue.get("url")
            )
        })

    # Highest similarity first.
    similar_issues.sort(
        key=lambda item: item["similarity_score"],
        reverse=True
    )

    return similar_issues[:max_results]
