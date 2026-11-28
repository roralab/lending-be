"""Readable, monotonic identifiers.

The original services used Postgres sequences to mint ids like ``CUS-000123`` and ``APP-000456``
that read well in test reports. One ``id_sequence`` row per prefix gives the same effect on both
Postgres and the SQLite used by tests, incremented inside the caller's own transaction.
"""

from __future__ import annotations

from sqlmodel import Field, SQLModel


class IdSequence(SQLModel, table=True):
    __tablename__ = "id_sequence"

    name: str = Field(primary_key=True, max_length=32)
    value: int = Field(default=0)
