"""B's snapshot of the onboarding A submitted, plus the officer's work on it (design 6.4).

Ported from the Java ``KycCase``. The documents list carries each file's per-officer review verdict
inline. Created and updated from the ``customer.onboarding_submitted`` / ``..._resubmitted`` events.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import JSONColumn, TimestampColumn


class KycCase(SQLModel, table=True):
    __tablename__ = "kyc_cases"

    id: str = Field(primary_key=True, max_length=16)
    customer_id: str = Field(max_length=16, index=True)
    phone: str | None = Field(default=None, max_length=10)
    email: str | None = Field(default=None, max_length=255)
    ocr: dict[str, Any] | None = Field(default=None, sa_column=Column(JSONColumn, nullable=True))
    profile: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONColumn, nullable=True)
    )
    face_score: int | None = Field(default=None)
    ekyc_attempts: int = Field(default=0)
    manual_data: bool = Field(default=False)
    review_flags: list[str] = Field(
        default_factory=list, sa_column=Column(JSONColumn, nullable=False)
    )
    aml_result: str = Field(default="CLEAR", max_length=16)
    priority: str = Field(default="GREEN", max_length=8)
    status: str = Field(default="PENDING", max_length=16)
    documents: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSONColumn, nullable=False)
    )
    ekyc_images: dict[str, Any] = Field(
        default_factory=dict, sa_column=Column(JSONColumn, nullable=False)
    )
    persona: str | None = Field(default=None, max_length=32)
    assignee: str | None = Field(default=None, max_length=64)
    info_request_rounds: int = Field(default=0)
    decision: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONColumn, nullable=True)
    )
    kyc_level: str | None = Field(default=None, max_length=16)
    submitted_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
    submitted_on: date
    decided_at: datetime | None = Field(
        default=None, sa_column=Column(TimestampColumn, nullable=True)
    )
