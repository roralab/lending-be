"""Phase 5 banker: kyc_cases.

Revision ID: 0006_phase5
Revises: 0005_phase4
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0006_phase5"
down_revision: str | None = "0005_phase4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "kyc_cases",
        sa.Column("id", sa.String(length=16), primary_key=True),
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("phone", sa.String(length=10), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("ocr", postgresql.JSONB(), nullable=True),
        sa.Column("profile", postgresql.JSONB(), nullable=True),
        sa.Column("face_score", sa.Integer(), nullable=True),
        sa.Column("ekyc_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("manual_data", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("review_flags", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("aml_result", sa.String(length=16), nullable=False, server_default="CLEAR"),
        sa.Column("priority", sa.String(length=8), nullable=False, server_default="GREEN"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="PENDING"),
        sa.Column("documents", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("ekyc_images", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("persona", sa.String(length=32), nullable=True),
        sa.Column("assignee", sa.String(length=64), nullable=True),
        sa.Column("info_request_rounds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("decision", postgresql.JSONB(), nullable=True),
        sa.Column("kyc_level", sa.String(length=16), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submitted_on", sa.Date(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_kyc_cases_customer_id", "kyc_cases", ["customer_id"])


def downgrade() -> None:
    op.drop_index("ix_kyc_cases_customer_id", table_name="kyc_cases")
    op.drop_table("kyc_cases")
