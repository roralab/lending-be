"""One row per eKYC attempt, so a tester can see what each try returned.

Ported from the Java ``EkycAttempt``. Purely an audit trail; the eKYC state machine lives on the
customer record.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import JSONColumn, TimestampColumn


class EkycAttempt(SQLModel, table=True):
    __tablename__ = "ekyc_attempts"

    id: int | None = Field(default=None, primary_key=True)
    customer_id: str = Field(max_length=16, index=True)
    kind: str = Field(max_length=16)  # ID_CARD | SELFIE
    outcome: str = Field(max_length=16)  # PASSED | FAILED | MANUAL
    reason_code: str | None = Field(default=None, max_length=32)
    face_score: int | None = Field(default=None)
    file_name: str | None = Field(default=None, max_length=255)
    ocr_data: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONColumn, nullable=True)
    )
    created_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
