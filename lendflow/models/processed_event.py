"""Consumer-side de-duplication.

Each (handler, event_id) pair is recorded once a handler has processed an event, so redelivery by
the in-process dispatcher is a no-op. Ported from the Java `consumer/ProcessedEvent`.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import TimestampColumn


class ProcessedEvent(SQLModel, table=True):
    __tablename__ = "processed_event"

    handler: str = Field(primary_key=True, max_length=128)
    event_id: str = Field(primary_key=True, max_length=64)
    processed_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
