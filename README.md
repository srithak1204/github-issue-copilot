# GitHub Issue Copilot

An AI-powered GitHub Issue Analyzer built using **Python, FastAPI, Streamlit, PostgreSQL, and Google Gemini**.

## 🚀 Live Demo

**Try the application here:**

[GitHub Issues Copilot – Live Application](https://app-issue-copilot-pwbxbwyxdjk2c7sldiwxmf.streamlit.app/)

**Backend API:** [FastAPI Backend](https://github-issue-copilot.onrender.com/)

**API Documentation:** [Swagger UI](https://github-issue-copilot.onrender.com/docs)


GitHub Issue Copilot helps developers understand, prioritize, and respond to GitHub issues using AI-generated analysis. It also supports human review, feedback collection, API usage tracking, and duplicate issue detection.

> **Important:** AI-generated responses are suggestions. The application requires human review and approval and does not automatically post responses to GitHub.

## Application Screenshots

### Dashboard
![Dashboard](screenshots/Screenshot%202026-12-10%20120115.png)

### Gemini API usage
![Gemini API usage1](screenshots/Screenshot%202026-12-10%20120956.png)
![Gemini API usage2](screenshots/Screenshot%202026-12-10%20121141.png)
![Gemini API usage3](screenshots/Screenshot%202026-12-10%20121208.png)

### Issue Analysis
![Issue Analysis1](screenshots/Screenshot%202026-12-10%20121330.png)
![Issue Analysis2](screenshots/Screenshot%202026-12-10%20121355.png)
![Issue Analysis3](screenshots/Screenshot%202026-12-10%20121417.png)
![Issue Analysis4](screenshots/Screenshot%202026-12-10%20121355.png)
![Issue Analysis4](screenshots/Screenshot%202026-12-10%20121438.png)

### Duplicate Detection
![Duplicate Detection](screenshots/Screenshot%202026-12-10%20121501.png)


## Features

### 1. GitHub Issue Retrieval
- Retrieve open issues from GitHub repositories using the GitHub REST API.
- Retrieve issues across multiple pages.
- Exclude pull requests from issue results.
- Store retrieved issue information in PostgreSQL.

### 2. AI-Powered Issue Analysis
Uses Google Gemini to generate:
- Issue summary.
- Issue classification: Bug, Feature Request, or Question.
- Priority: Low, Medium, or High.
- Troubleshooting steps.
- Suggested response for the issue.

### 3. Gemini Model Fallback and Error Handling
- Supports primary and fallback Gemini models.
- Handles API quota errors and temporary service failures.
- Supports retry logic.
- Handles malformed or unsuccessful model responses.

### 4. PostgreSQL Integration
Stores GitHub issue information and AI-generated analysis results.

### 5. Human Approval Workflow
- Review AI-generated suggested responses.
- Edit responses before submitting a decision.
- Approve or reject suggested responses.
- Maintain an approval history.
- Prevent automatic publication of unreviewed AI responses.

### 6. Feedback Collection
- Submit positive or negative feedback.
- Add optional feedback comments.
- Retrieve feedback summary metrics.

### 7. Gemini API Usage Tracking
Track API activity, including:
- Gemini model used.
- Request success or failure.
- Retry attempts.
- Response latency.
- Token usage when available.
- Error information.

### 8. Duplicate Issue Detection
- Compare issue titles and descriptions.
- Use TF-IDF vectorization.
- Calculate cosine similarity scores.
- Identify potentially similar issues.
- Display similarity scores and clickable GitHub links.

## Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python |
| Frontend | Streamlit |
| Backend | FastAPI |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| AI Integration | Google Gemini |
| GitHub Integration | GitHub REST API |
| HTTP Requests | Requests |
| Duplicate Detection | Scikit-learn |
| Data Validation | Pydantic |
| Version Control | Git and GitHub |

## Architecture

The application follows a frontend-backend architecture.

```mermaid
flowchart TD
    USER["User / Developer"]
    FRONTEND["Streamlit Frontend"]
    API["FastAPI Backend"]

    GITHUB["GitHub REST API"]
    GEMINI["Google Gemini API"]
    DATABASE[("PostgreSQL Database")]

    ANALYSIS["AI Analysis Service"]
    DUPLICATE["Duplicate Detection Service"]
    REVIEW["Human Review and Feedback"]
    USAGE["API Usage Tracking"]

    USER --> FRONTEND
    FRONTEND -->|"HTTP Requests"| API

    API -->|"Retrieve Issues"| GITHUB
    API --> ANALYSIS
    ANALYSIS -->|"Generate Analysis"| GEMINI

    API <-->|"Store and Retrieve Data"| DATABASE

    API --> DUPLICATE
    DUPLICATE -->|"Similarity Results"| API

    API --> REVIEW
    REVIEW --> DATABASE

    ANALYSIS --> USAGE
    USAGE --> DATABASE

    API -->|"JSON Responses"| FRONTEND
    FRONTEND --> USER
```

### Application Workflow

1. The user enters a GitHub repository owner and repository name.
2. Streamlit sends a request to the FastAPI backend.
3. FastAPI retrieves open issues using the GitHub REST API.
4. Retrieved issues are stored in PostgreSQL.
5. The user selects an issue for AI analysis.
6. The backend sends the issue information to Gemini.
7. Gemini generates a summary, classification, priority, troubleshooting steps, and suggested response.
8. The analysis is stored in PostgreSQL.
9. The user reviews and edits the suggested response.
10. The user explicitly approves or rejects the response.
11. Feedback and API usage information are stored for monitoring.
12. Duplicate detection identifies potentially similar issues in the repository.

## Project Structure

```text
github-issue-copilot/
│
├── backend/
│   ├── database/
│   │   ├── connection.py
│   │   ├── crud.py
│   │   └── models.py
│   │
│   ├── routes/
│   │   ├── analysis.py
│   │   └── issues.py
│   │
│   ├── services/
│   │   ├── analysis_service.py
│   │   ├── duplicate_service.py
│   │   ├── github_service.py
│   │   └── llm_service.py
│   │
│   ├── init_db.py
│   ├── schemas.py
│   └── main.py
│
├── frontend/
│   └── app.py
├── screenshots/
│   ├── Screenshot 2026-12-10 120115.png
│   ├── Screenshot 2026-12-10 120956.png
│   ├── Screenshot 2026-12-10 121141.png
│   ├── Screenshot 2026-12-10 121208.png
│   ├── Screenshot 2026-12-10 121330.png
│   ├── Screenshot 2026-12-10 121355.png
│   ├── Screenshot 2026-12-10 121417.png
│   ├── Screenshot 2026-12-10 121438.png
│   └── Screenshot 2026-12-10 121501.png
│
├── README.md
├── requirements.txt
└── .gitignore
```

## Installation and Setup

### Prerequisites

- Python 3.10 or later.
- PostgreSQL.
- Git.
- Google Gemini API key.
- GitHub account.

### 1. Clone the Repository

```bash
git clone https://github.com/srithak1204/github-issue-copilot.git

cd github-issue-copilot
```

### 2. Create a Virtual Environment

Windows PowerShell:

```powershell
python -m venv .venv

.\.venv\Scripts\Activate.ps1
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure PostgreSQL

Create a PostgreSQL database:

```sql
CREATE DATABASE github_issue_copilot;
```

### 5. Configure Environment Variables

Create a `.env` file inside the `backend` directory.

```env
DATABASE_URL=postgresql://YOUR_DB_USER:YOUR_DB_PASSWORD@localhost:5432/github_issue_copilot

GEMINI_API_KEY=YOUR_GEMINI_API_KEY

GITHUB_TOKEN=YOUR_GITHUB_TOKEN

GEMINI_MODEL=gemini-3.8-flash

GEMINI_FALLBACK_MODEL=gemini-3.6-flash
```

Replace the placeholders with your actual credentials.

The GitHub token is optional for public repositories, but authenticated access can help with GitHub API rate limits.

### 6. Initialize the Database

Navigate to the backend directory:

```powershell
cd backend
```

Run:

```powershell
python init_db.py
```

### 7. Start the FastAPI Backend

From the backend directory:

```powershell
uvicorn main:app --reload
```

Backend URL:

```text
http://127.0.0.1:8000
```

FastAPI Swagger documentation:

```text
http://127.0.0.1:8000/docs
```

### 8. Start the Streamlit Frontend

Open another terminal, activate the virtual environment, and navigate to the frontend directory:

```powershell
cd frontend
```

Run:

```powershell
streamlit run app.py
```

The Streamlit application will open in your browser.

The frontend uses `API_BASE_URL` to configure the backend address. Its default is the local FastAPI server.

## API Endpoints

The following endpoints are exposed by the FastAPI application.

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | API status |
| GET | `/health` | Database health check |
| GET | `/issues` | Retrieve and store GitHub issues |
| POST | `/analyze` | Analyze a GitHub issue |
| POST | `/analyze/batch` | Analyze multiple issues |
| GET | `/analysis/{owner}/{repo}/{issue_number}` | Retrieve saved analysis |
| PUT | `/analysis/{owner}/{repo}/{issue_number}/response` | Update suggested response |
| POST | `/analysis/{owner}/{repo}/{issue_number}/approval` | Approve or reject response |
| POST | `/analysis/{owner}/{repo}/{issue_number}/feedback` | Submit feedback |
| GET | `/feedback/summary/{owner}/{repo}` | Retrieve feedback metrics |
| GET | `/usage/summary` | Retrieve API usage metrics |
| GET | `/usage/logs` | Retrieve recent API usage logs |
| GET | `/duplicates/{owner}/{repo}/{issue_number}` | Find similar issues |

Refer to FastAPI Swagger documentation at `/docs` for request schemas and interactive testing.

## Database

PostgreSQL is used to persist application data.

The database models include:

- GitHub issues.
- AI-generated issue analyses.
- Approval history.
- Analysis feedback.
- Gemini API usage logs.

This allows the application to retrieve previous analyses, preserve review decisions, and monitor API activity.

## Testing

The following manual testing scenarios are part of the application validation workflow:

- GitHub issue retrieval.
- Database connectivity.
- Single-issue analysis.
- Batch issue analysis.
- Retrieval of existing analysis.
- Suggested response editing.
- Approval and rejection workflow.
- Feedback submission.
- API usage tracking.
- Duplicate issue detection.
- Error handling for GitHub and Gemini API failures.
- Verification that responses are not automatically posted to GitHub.

## Security Considerations

- Keep API keys and credentials in environment variables.
- Never commit `.env` files.
- Use HTTPS for deployed services.
- Restrict PostgreSQL network access.
- Use appropriate GitHub token permissions.
- Add authentication and authorization before exposing the application publicly.
- Configure CORS to allow only trusted frontend origins.

## Future Improvements

- Automated unit and integration testing.
- User authentication and role-based access control.
- Improved duplicate detection using semantic embeddings.
- Configurable similarity thresholds.
- Production monitoring and logging.
- Database migration management.
- Cloud deployment.

## Author

**GitHub:** [srithak1204](https://github.com/srithak1204)

## License

No license is currently included in this repository. A license can be added when the project’s reuse and distribution terms are decided.
