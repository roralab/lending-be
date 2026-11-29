"""Collateral declared by the customer; B appraises it and C pledges it (design section 6.10).

Ported from the Java ``Collateral``. The appraisal and pledge blobs are written from events.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import JSONColumn


class Collateral(SQLModel, table=True):
    __tablename__ = "collaterals"

    id: str = Field(primary_key=True, max_length=16)
    customer_id: str = Field(max_length=16, index=True)
    application_id: str = Field(max_length=16, index=True)
    type: str = Field(max_length=16)
    description: str = Field(max_length=255)
    estimated_value: int
    ownership: str = Field(max_length=16)
    manufacture_year: int | None = Field(default=None)
    status: str = Field(default="DECLARED", max_length=20)
    appraisal: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONColumn, nullable=True)
    )
    rejection_reason: str | None = Field(default=None, max_length=255)
    pledge: dict[str, Any] | None = Field(default=None, sa_column=Column(JSONColumn, nullable=True))
    released_at: date | None = Field(default=None)
