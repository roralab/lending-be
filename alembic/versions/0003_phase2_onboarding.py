"""Phase 2 onboarding: documents and ekyc_attempts.

Revision ID: 0003_phase2
Revises: 0002_phase1
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003_phase2"
down_revision: str | None = "0002_phase1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", sa.String(length=16), primary_key=True),
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("object_path", sa.String(length=255), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=True),
        sa.Column("scan_status", sa.String(length=16), nullable=False, server_default="PENDING"),
        sa.Column("scanned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("review_verdict", sa.String(length=16), nullable=True),
        sa.Column("review_reason", sa.String(length=32), nullable=True),
        sa.Column("review_note", sa.String(length=500), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("after_info_request", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("collateral_id", sa.String(length=16), nullable=True),
        sa.Column("deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_documents_customer_id", "documents", ["customer_id"])
    op.create_index("ix_documents_collateral_id", "documents", ["collateral_id"])

    op.create_table(
        "ekyc_attempts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("reason_code", sa.String(length=32), nullable=True),
        sa.Column("face_score", sa.Integer(), nullable=True),
        sa.Column("file_name", sa.String(length=255), nullable=True),
        sa.Column("ocr_data", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ekyc_attempts_customer_id", "ekyc_attempts", ["customer_id"])


def downgrade() -> None:
    op.drop_index("ix_ekyc_attempts_customer_id", table_name="ekyc_attempts")
    op.drop_table("ekyc_attempts")
    op.drop_index("ix_documents_collateral_id", table_name="documents")
    op.drop_index("ix_documents_customer_id", table_name="documents")
    op.drop_table("documents")
