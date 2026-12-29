"""Collateral appraisals, security over collateral, audit trail and credit history.

Only new tables, so the previous version of the application keeps working on this schema.

Revision ID: 0007_collateral
Revises: 0006_phase5
Create Date: 2026-12-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0007_collateral"
down_revision: str | None = "0006_phase5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "appraisals",
        sa.Column("id", sa.String(length=16), primary_key=True),
        sa.Column("collateral_id", sa.String(length=16), nullable=False),
        sa.Column("application_id", sa.String(length=16), nullable=False),
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("declared_value", sa.BigInteger(), nullable=False),
        sa.Column("manufacture_year", sa.Integer(), nullable=True),
        sa.Column("ownership", sa.String(length=16), nullable=True),
        sa.Column("documents", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("appraiser", sa.String(length=64), nullable=True),
        sa.Column("value", sa.BigInteger(), nullable=True),
        sa.Column("max_ltv", sa.Integer(), nullable=True),
        sa.Column("max_amount", sa.BigInteger(), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("rejection_reason", sa.String(length=255), nullable=True),
        sa.Column("created_on", sa.Date(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("appraised_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("persona", sa.String(length=32), nullable=True),
    )
    op.create_index("ix_appraisals_collateral_id", "appraisals", ["collateral_id"], unique=True)
    op.create_index("ix_appraisals_application_id", "appraisals", ["application_id"])
    op.create_index("ix_appraisals_customer_id", "appraisals", ["customer_id"])

    op.create_table(
        "collateral_pledges",
        sa.Column("collateral_id", sa.String(length=16), primary_key=True),
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("application_id", sa.String(length=16), nullable=True),
        sa.Column("contract_no", sa.String(length=24), nullable=True),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("value", sa.BigInteger(), nullable=True),
        sa.Column("max_ltv", sa.Integer(), nullable=True),
        sa.Column("max_amount", sa.BigInteger(), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("registration_no", sa.String(length=32), nullable=True),
        sa.Column("registered_on", sa.Date(), nullable=True),
        sa.Column("maker", sa.String(length=64), nullable=True),
        sa.Column("checker", sa.String(length=64), nullable=True),
        sa.Column("release_due_on", sa.Date(), nullable=True),
        sa.Column("released_on", sa.Date(), nullable=True),
        sa.Column("released_by", sa.String(length=64), nullable=True),
    )
    for column in ("customer_id", "application_id", "contract_no"):
        op.create_index(f"ix_collateral_pledges_{column}", "collateral_pledges", [column])

    op.create_table(
        "decision_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("entity_type", sa.String(length=16), nullable=False),
        sa.Column("entity_id", sa.String(length=24), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("from_status", sa.String(length=24), nullable=True),
        sa.Column("to_status", sa.String(length=24), nullable=True),
        sa.Column("reason", sa.String(length=1000), nullable=True),
    )
    op.create_index("ix_decision_log_entity_id", "decision_log", ["entity_id"])

    op.create_table(
        "credit_history",
        sa.Column("contract_no", sa.String(length=24), primary_key=True),
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("max_dpd", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_credit_history_customer_id", "credit_history", ["customer_id"])


def downgrade() -> None:
    op.drop_table("credit_history")
    op.drop_table("decision_log")
    op.drop_table("collateral_pledges")
    op.drop_table("appraisals")
