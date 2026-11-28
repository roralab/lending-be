"""An uploaded supporting or collateral document (design section 3).

Only the object-store path is kept here; the bytes live outside the database. A SHA-256 of the
content lets a repeated upload be recognised, and the banker's per-file verdict (once one exists)
rides along so the customer can be told what to fix. Ported from the Java ``DocumentRecord``.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import TimestampColumn

# Collateral documents are uploaded before the collateral exists, and start in this scope.
DRAFT_COLLATERAL = "DRAFT"


class DocumentRecord(SQLModel, table=True):
    __tablename__ = "documents"

    id: str = Field(primary_key=True, max_length=16)
    customer_id: str = Field(max_length=16, index=True)
    type: str = Field(max_length=32)
    file_name: str = Field(max_length=255)
    size: int = Field(sa_column_kwargs={"name": "size_bytes"})
    content_type: str = Field(max_length=100)
    object_path: str = Field(max_length=255)
    # SHA-256 of the bytes, so the same file sent twice can be recognised.
    content_hash: str | None = Field(default=None, max_length=64)
    scan_status: str = Field(default="PENDING", max_length=16)
    scanned_at: datetime | None = Field(
        default=None, sa_column=Column(TimestampColumn, nullable=True)
    )
    uploaded_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))

    # A banker's verdict on this one file; null until one has looked at it.
    review_verdict: str | None = Field(default=None, max_length=16)
    review_reason: str | None = Field(default=None, max_length=32)
    review_note: str | None = Field(default=None, max_length=500)
    reviewed_at: datetime | None = Field(
        default=None, sa_column=Column(TimestampColumn, nullable=True)
    )

    # True when uploaded after the bank's latest information request.
    after_info_request: bool = Field(default=False)
    # None for onboarding documents, DRAFT or a collateral id for collateral documents.
    collateral_id: str | None = Field(default=None, max_length=16, index=True)
    deleted: bool = Field(default=False)

    @property
    def refused(self) -> bool:
        return self.review_verdict == "REJECTED"
