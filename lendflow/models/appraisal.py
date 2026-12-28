"""An appraisal job for the collateral of a secured loan (design section 6.10).

Ported from the Java banker ``Appraisal``. One job per collateral: the appraiser values it or
refuses it, and the valuation expires after its validity date.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import BigInteger, Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import JSONColumn, TimestampColumn


class Appraisal(SQLModel, table=True):
    __tablename__ = "appraisals"

    id: str = Field(primary_key=True, max_length=16)
    collateral_id: str = Field(max_length=16, unique=True, index=True)
    application_id: str = Field(max_length=16, index=True)
    customer_id: str = Field(max_length=16, index=True)
    type: str = Field(max_length=16)
    description: str | None = Field(default=None, max_length=255)
    declared_value: int = Field(sa_type=BigInteger)
    manufacture_year: int | None = Field(default=None)
    ownership: str | None = Field(default=None, max_length=16)
    documents: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSONColumn, nullable=False)
    )
    status: str = Field(default="UNDER_APPRAISAL", max_length=20)
    appraiser: str | None = Field(default=None, max_length=64)
    value: int | None = Field(default=None, sa_type=BigInteger)
    max_ltv: int | None = Field(default=None)
    max_amount: int | None = Field(default=None, sa_type=BigInteger)
    valid_until: date | None = Field(default=None)
    note: str | None = Field(default=None, max_length=500)
    rejection_reason: str | None = Field(default=None, max_length=255)
    created_on: date
    due_on: date
    appraised_at: datetime | None = Field(
        default=None, sa_column=Column(TimestampColumn, nullable=True)
    )
    persona: str | None = Field(default=None, max_length=32)
