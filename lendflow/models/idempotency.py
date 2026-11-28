"""Idempotency records.

Every write API accepts an ``Idempotency-Key``; the first response for a key is stored and replayed
on a repeat, which is what makes double-submit safe and testable. Ported from the Java
`idempotency/IdempotencyRecord`.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import TimestampColumn


class IdempotencyRecord(SQLModel, table=True):
    __tablename__ = "idempotency"

    key: str = Field(primary_key=True, max_length=200)
    method: str = Field(max_length=10)
    path: str = Field(max_length=500)
    status_code: int
    response_body: str | None = Field(default=None)
    created_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
