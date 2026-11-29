"""The customer's loan request, plus A's copy of B's assessment and decision.

Design section 8.1, ``loan_requests``. The assessment, decision and offer blobs are written from
the events B publishes. Ported from the Java ``LoanRequest``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import JSONColumn, TimestampColumn


class LoanRequest(SQLModel, table=True):
    __tablename__ = "loan_requests"

    id: str = Field(primary_key=True, max_length=16)
    customer_id: str = Field(max_length=16, index=True)
    product: str = Field(max_length=4)
    amount: int
    term_months: int
    purpose: str = Field(max_length=64)
    status: str = Field(default="SUBMITTED", max_length=20)
    created_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
    updated_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))

    quote: dict[str, Any] = Field(sa_column=Column(JSONColumn, nullable=False))
    assessment: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONColumn, nullable=True)
    )
    decision: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONColumn, nullable=True)
    )
    offer: dict[str, Any] | None = Field(default=None, sa_column=Column(JSONColumn, nullable=True))
    history: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSONColumn, nullable=False)
    )

    collateral_id: str | None = Field(default=None, max_length=16)
    contract_no: str | None = Field(default=None, max_length=24)
    # True while A is waiting for B or C to answer about this application.
    syncing: bool = Field(default=False)

    def move_to(self, status: str, note: str | None) -> None:
        self.status = status
        self.updated_at = datetime.now(UTC)
        entry: dict[str, Any] = {"status": status, "at": self.updated_at.isoformat()}
        if note is not None:
            entry["note"] = note
        self.history = [*self.history, entry]
