"""In-app notification, created from the events A receives (design section 8.1).

Ported from the Java ``Notification``.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import TimestampColumn


class Notification(SQLModel, table=True):
    __tablename__ = "notifications"

    id: str = Field(primary_key=True, max_length=16)
    customer_id: str = Field(max_length=16, index=True)
    created_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
    title: str = Field(max_length=120)
    body: str = Field(max_length=500)
    read: bool = Field(default=False, sa_column_kwargs={"name": "is_read"})
    link: str | None = Field(default=None, max_length=255)
