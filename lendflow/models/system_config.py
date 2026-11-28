"""Small key/value system configuration, including the business date."""

from __future__ import annotations

from sqlmodel import Field, SQLModel


class SystemConfig(SQLModel, table=True):
    __tablename__ = "system_config"

    key: str = Field(primary_key=True, max_length=64)
    value: str = Field(max_length=255)
