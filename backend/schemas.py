from typing import Literal

from pydantic import BaseModel, Field


class AnalyzeRequest(BaseModel):
    owner: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"^[A-Za-z0-9-]+$"
    )

    repo: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"^[A-Za-z0-9._-]+$"
    )

    issue_number: int = Field(
        gt=0
    )


class BatchAnalyzeRequest(BaseModel):
    owner: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"^[A-Za-z0-9-]+$"
    )

    repo: str = Field(
        min_length=1,
        max_length=100,
        pattern=r"^[A-Za-z0-9._-]+$"
    )

    issue_numbers: list[int] = Field(
        min_length=1,
        max_length=5
    )





class ApprovalRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    edited_response: str = Field(
        min_length=1,
        max_length=10000
    )


class FeedbackRequest(BaseModel):
    rating: Literal["positive", "negative"]
    comment: str | None = Field(default=None, max_length=2000)
