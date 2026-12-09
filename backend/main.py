from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from database.connection import get_db
from routes.issues import router as issues_router
from routes.analysis import router as analysis_router
from dotenv import load_dotenv
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


app = FastAPI(
    title="GitHub Issues Copilot",
    description=(
        "Retrieve GitHub issues, analyze them with Gemini, "
        "and store results in PostgreSQL. Suggested responses are never posted automatically."
    ),
    version="1.1.0",
)


@app.get("/", tags=["Health"])
def home():
    return {"status": "ok", "message": "GitHub Issues Copilot API is running."}


@app.get("/health", tags=["Health"])
def health(db: Session = Depends(get_db)):
    """Readiness check: confirms the API can reach PostgreSQL."""
    try:
        db.execute(text("SELECT 1"))
        return {"status": "healthy", "database": "connected"}
    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="API is running, but PostgreSQL is unavailable.",
        ) from error


app.include_router(issues_router)
app.include_router(analysis_router)
