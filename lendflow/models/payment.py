"""A payment and how it was allocated (design section 6.9).

Ported from the Java ``Payment``. The allocation blob records how one payment was split across
penalty, overdue interest/principal and the instalments to come.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import JSONColumn, TimestampColumn


class Payment(SQLModel, table=True):
    __tablename__ = "payments"

    id: str = Field(primary_key=True, max_length=24)
    contract_no: str = Field(max_length=24, index=True)
    customer_id: str = Field(max_length=16, index=True)
    type: str = Field(max_length=16)
    source: str = Field(max_length=16)
    amount: int
    value_date: date
    status: str = Field(default="PROCESSING", max_length=16)
    allocation: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONColumn, nullable=True)
    )
    created_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
    recorded_by: str | None = Field(default=None, max_length=64)
