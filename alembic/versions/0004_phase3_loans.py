"""Phase 3 loans: loan_requests, collaterals, loan_drafts, notifications, applications (banker).

Revision ID: 0004_phase3
Revises: 0003_phase2
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004_phase3"
down_revision: str | None = "0003_phase2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "loan_requests",
        sa.Column("id", sa.String(length=16), primary_key=True),
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("product", sa.String(length=4), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("term_months", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("quote", postgresql.JSONB(), nullable=False),
        sa.Column("assessment", postgresql.JSONB(), nullable=True),
        sa.Column("decision", postgresql.JSONB(), nullable=True),
        sa.Column("offer", postgresql.JSONB(), nullable=True),
        sa.Column("history", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("collateral_id", sa.String(length=16), nullable=True),
        sa.Column("contract_no", sa.String(length=24), nullable=True),
        sa.Column("syncing", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_loan_requests_customer_id", "loan_requests", ["customer_id"])

    op.create_table(
        "collaterals",
        sa.Column("id", sa.String(length=16), primary_key=True),
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("application_id", sa.String(length=16), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("estimated_value", sa.BigInteger(), nullable=False),
        sa.Column("ownership", sa.String(length=16), nullable=False),
        sa.Column("manufacture_year", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("appraisal", postgresql.JSONB(), nullable=True),
        sa.Column("rejection_reason", sa.String(length=255), nullable=True),
        sa.Column("pledge", postgresql.JSONB(), nullable=True),
        sa.Column("released_at", sa.Date(), nullable=True),
    )
    op.create_index("ix_collaterals_customer_id", "collaterals", ["customer_id"])
    op.create_index("ix_collaterals_application_id", "collaterals", ["application_id"])

    op.create_table(
        "loan_drafts",
        sa.Column("id", sa.String(length=16), primary_key=True),
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("product", sa.String(length=4), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column("step", sa.String(length=32), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_on", sa.Date(), nullable=False),
        sa.UniqueConstraint("customer_id", "product", name="uq_loan_draft_customer_product"),
    )
    op.create_index("ix_loan_drafts_customer_id", "loan_drafts", ["customer_id"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.String(length=16), primary_key=True),
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("body", sa.String(length=500), nullable=False),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("link", sa.String(length=255), nullable=True),
    )
    op.create_index("ix_notifications_customer_id", "notifications", ["customer_id"])

    op.create_table(
        "applications",
        sa.Column("id", sa.String(length=16), primary_key=True),
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("product", sa.String(length=4), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("term_months", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.String(length=64), nullable=False),
        sa.Column("monthly_income", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("existing_monthly_debt", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("employment_type", sa.String(length=16), nullable=True),
        sa.Column("persona", sa.String(length=32), nullable=True),
        sa.Column("quote", postgresql.JSONB(), nullable=True),
        sa.Column("collateral", postgresql.JSONB(), nullable=True),
        sa.Column("collateral_id", sa.String(length=16), nullable=True),
        sa.Column("requested_on", sa.Date(), nullable=False),
        sa.Column("credit_score", sa.Integer(), nullable=True),
        sa.Column("risk_grade", sa.String(length=1), nullable=True),
        sa.Column("annual_rate", sa.Float(), nullable=True),
        sa.Column("dti", sa.Float(), nullable=True),
        sa.Column("auto_outcome", sa.String(length=16), nullable=True),
        sa.Column("reason_codes", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("breakdown", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("decision", postgresql.JSONB(), nullable=True),
        sa.Column("offer", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_applications_customer_id", "applications", ["customer_id"])


def downgrade() -> None:
    op.drop_index("ix_applications_customer_id", table_name="applications")
    op.drop_table("applications")
    op.drop_index("ix_notifications_customer_id", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_loan_drafts_customer_id", table_name="loan_drafts")
    op.drop_table("loan_drafts")
    op.drop_index("ix_collaterals_application_id", table_name="collaterals")
    op.drop_index("ix_collaterals_customer_id", table_name="collaterals")
    op.drop_table("collaterals")
    op.drop_index("ix_loan_requests_customer_id", table_name="loan_requests")
    op.drop_table("loan_requests")
