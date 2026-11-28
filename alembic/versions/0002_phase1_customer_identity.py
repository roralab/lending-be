"""Phase 1 customer identity: customers, otp_challenges, id_sequence.

Revision ID: 0002_phase1
Revises: 0001_phase0
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002_phase1"
down_revision: str | None = "0001_phase0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "id_sequence",
        sa.Column("name", sa.String(length=32), primary_key=True),
        sa.Column("value", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "customers",
        sa.Column("id", sa.String(length=16), primary_key=True),
        sa.Column("phone", sa.String(length=10), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("persona", sa.String(length=32), nullable=True),
        sa.Column("aml_result", sa.String(length=16), nullable=False, server_default="CLEAR"),
        sa.Column("kyc_level", sa.String(length=16), nullable=True),
        sa.Column("ocr_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("id_card", postgresql.JSONB(), nullable=True),
        sa.Column("selfie", postgresql.JSONB(), nullable=True),
        sa.Column("face_failure_date", sa.Date(), nullable=True),
        sa.Column("face_failure_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.Date(), nullable=True),
        sa.Column("review_flags", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("profile", postgresql.JSONB(), nullable=True),
        sa.Column("info_request", postgresql.JSONB(), nullable=True),
        sa.Column("info_request_rounds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rejection", postgresql.JSONB(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("syncing", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_unique_constraint("uq_customers_phone", "customers", ["phone"])
    op.create_index("ix_customers_phone", "customers", ["phone"])

    op.create_table(
        "otp_challenges",
        sa.Column("id", sa.String(length=16), primary_key=True),
        sa.Column("purpose", sa.String(length=16), nullable=False),
        sa.Column("subject", sa.String(length=32), nullable=False),
        sa.Column("phone", sa.String(length=10), nullable=False),
        sa.Column("code_hash", sa.String(length=128), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("wrong_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("send_times", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("used", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_otp_challenges_subject", "otp_challenges", ["subject"])


def downgrade() -> None:
    op.drop_index("ix_otp_challenges_subject", table_name="otp_challenges")
    op.drop_table("otp_challenges")
    op.drop_index("ix_customers_phone", table_name="customers")
    op.drop_constraint("uq_customers_phone", "customers", type_="unique")
    op.drop_table("customers")
    op.drop_table("id_sequence")
