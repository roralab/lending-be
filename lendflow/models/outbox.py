"""Transactional outbox.

One row per event, written in the same transaction as the business change (design section 3). An
in-process relay dispatches unpublished rows after the transaction commits, so no event is lost if
the process dies between the write and the dispatch. Ported from the Java `outbox/OutboxEntry`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import JSONColumn, TimestampColumn


class OutboxEntry(SQLModel, table=True):
    __tablename__ = "outbox"

    id: int | None = Field(default=None, primary_key=True)
    event_id: str = Field(max_length=64, unique=True, index=True)
    event_type: str = Field(max_length=64)
    topic: str = Field(max_length=64)
    message_key: str | None = Field(default=None, max_length=64)
    envelope: dict[str, Any] = Field(sa_column=Column(JSONColumn, nullable=False))
    created_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
    publish_after: datetime = Field(sa_column=Column(TimestampColumn, nullable=False, index=True))
    published_at: datetime | None = Field(
        default=None, sa_column=Column(TimestampColumn, nullable=True)
    )
    attempts: int = Field(default=0)
    last_error: str | None = Field(default=None, max_length=1000)
