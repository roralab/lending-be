"""A loan the customer started and has not sent (``loan_drafts``).

Kept on the server, one per customer per product, never validated, and dropped when the loan is
sent or 30 business days after the last change. Ported from the Java ``LoanDraft``.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import Column, UniqueConstraint
from sqlmodel import Field, SQLModel

from lendflow.models._types import JSONColumn, TimestampColumn


class LoanDraft(SQLModel, table=True):
    __tablename__ = "loan_drafts"
    __table_args__ = (
        UniqueConstraint("customer_id", "product", name="uq_loan_draft_customer_product"),
    )

    id: str = Field(primary_key=True, max_length=16)
    customer_id: str = Field(max_length=16, index=True)
    product: str = Field(max_length=4)
    data: dict[str, Any] = Field(sa_column=Column(JSONColumn, nullable=False))
    step: str | None = Field(default=None, max_length=32)
    started_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
    updated_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
    # The business date of the last change, from which the 30-day life is counted.
    updated_on: date = Field()
