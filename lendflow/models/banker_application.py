"""B's own copy of a loan application and its assessment (design sections 6.6, 6.7).

Ported from the Java banker ``Application`` (with the score breakdown kept inline as JSON rather
than a separate table). B creates this on ``loan.requested`` and drives it through the automatic
decision table; a human acts only on what reaches manual review.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import JSONColumn, TimestampColumn


class BankerApplication(SQLModel, table=True):
    __tablename__ = "applications"

    id: str = Field(primary_key=True, max_length=16)
    customer_id: str = Field(max_length=16, index=True)
    product: str = Field(max_length=4)
    amount: int
    term_months: int
    purpose: str = Field(max_length=64)
    monthly_income: int = Field(default=0)
    existing_monthly_debt: int = Field(default=0)
    employment_type: str | None = Field(default=None, max_length=16)
    persona: str | None = Field(default=None, max_length=32)
    quote: dict[str, Any] | None = Field(default=None, sa_column=Column(JSONColumn, nullable=True))
    collateral: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONColumn, nullable=True)
    )
    collateral_id: str | None = Field(default=None, max_length=16)
    requested_on: date = Field()

    credit_score: int | None = Field(default=None)
    risk_grade: str | None = Field(default=None, max_length=1)
    annual_rate: float | None = Field(default=None)
    dti: float | None = Field(default=None)
    auto_outcome: str | None = Field(default=None, max_length=16)
    reason_codes: list[str] = Field(
        default_factory=list, sa_column=Column(JSONColumn, nullable=False)
    )
    breakdown: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSONColumn, nullable=False)
    )

    status: str = Field(default="SUBMITTED", max_length=20)
    decision: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONColumn, nullable=True)
    )
    offer: dict[str, Any] | None = Field(default=None, sa_column=Column(JSONColumn, nullable=True))
    created_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
