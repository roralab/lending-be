"""The audit trail: who did what to a case, and the note they left.

Ported from the Java banker ``DecisionLog``.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import TimestampColumn


class DecisionLog(SQLModel, table=True):
    __tablename__ = "decision_log"

    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))
    actor: str = Field(max_length=64)
    role: str = Field(max_length=32)
    entity_type: str = Field(max_length=16)
    entity_id: str = Field(max_length=24, index=True)
    action: str = Field(max_length=32)
    from_status: str | None = Field(default=None, max_length=24)
    to_status: str | None = Field(default=None, max_length=24)
    reason: str | None = Field(default=None, max_length=1000)
