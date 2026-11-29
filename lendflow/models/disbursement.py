"""A disbursement order under maker-checker control, and the end-of-day run log.

Ported from the Java ``DisbursementOrder`` and ``EodRun``.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import TimestampColumn


class DisbursementOrder(SQLModel, table=True):
    __tablename__ = "disbursement_orders"

    id: str = Field(primary_key=True, max_length=16)
    contract_no: str = Field(max_length=24, index=True)
    maker: str = Field(max_length=64)
    checker: str | None = Field(default=None, max_length=64)
    status: str = Field(default="PENDING", max_length=16)
    amount: int
    created_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
    decided_at: datetime | None = Field(
        default=None, sa_column=Column(TimestampColumn, nullable=True)
    )
    reject_reason: str | None = Field(default=None, max_length=500)
    transaction_ref: str | None = Field(default=None, max_length=32)
    note: str | None = Field(default=None, max_length=500)


class EodRun(SQLModel, table=True):
    __tablename__ = "eod_runs"

    id: int | None = Field(default=None, primary_key=True)
    business_date: date
    started_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
    finished_at: datetime | None = Field(
        default=None, sa_column=Column(TimestampColumn, nullable=True)
    )
    status: str = Field(default="RUNNING", max_length=16)
    contracts_processed: int = Field(default=0)
    status_changes: int = Field(default=0)
    note: str | None = Field(default=None, max_length=1000)
