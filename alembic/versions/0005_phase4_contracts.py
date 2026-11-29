"""Phase 4 contracts: contracts, schedule_items, payments, disbursement_orders, eod_runs.

Revision ID: 0005_phase4
Revises: 0004_phase3
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005_phase4"
down_revision: str | None = "0004_phase3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "contracts",
        sa.Column("contract_no", sa.String(length=24), primary_key=True),
        sa.Column("application_id", sa.String(length=16), nullable=False),
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("borrower_name", sa.String(length=120), nullable=True),
        sa.Column("product", sa.String(length=4), nullable=False),
        sa.Column("principal", sa.BigInteger(), nullable=False),
        sa.Column("rate", sa.Float(), nullable=False),
        sa.Column("term_months", sa.Integer(), nullable=False),
        sa.Column("fee", sa.BigInteger(), nullable=False),
        sa.Column("net_amount", sa.BigInteger(), nullable=False),
        sa.Column("emi", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_on", sa.Date(), nullable=False),
        sa.Column("sign_deadline", sa.Date(), nullable=False),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("disbursed_on", sa.Date(), nullable=True),
        sa.Column("first_due_date", sa.Date(), nullable=True),
        sa.Column("penalty_accrued", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("penalty_paid", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("dpd", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("debt_group", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("collateral_id", sa.String(length=16), nullable=True),
        sa.Column("settled_on", sa.Date(), nullable=True),
        sa.Column("closed_on", sa.Date(), nullable=True),
        sa.Column("last_due_date", sa.Date(), nullable=True),
    )
    op.create_index("ix_contracts_application_id", "contracts", ["application_id"])
    op.create_index("ix_contracts_customer_id", "contracts", ["customer_id"])

    op.create_table(
        "schedule_items",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("contract_no", sa.String(length=24), nullable=False),
        sa.Column("no", sa.Integer(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("principal", sa.BigInteger(), nullable=False),
        sa.Column("interest", sa.BigInteger(), nullable=False),
        sa.Column("paid_principal", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("paid_interest", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.create_index("ix_schedule_items_contract_no", "schedule_items", ["contract_no"])

    op.create_table(
        "payments",
        sa.Column("id", sa.String(length=24), primary_key=True),
        sa.Column("contract_no", sa.String(length=24), nullable=False),
        sa.Column("customer_id", sa.String(length=16), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("value_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("allocation", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_by", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_payments_contract_no", "payments", ["contract_no"])
    op.create_index("ix_payments_customer_id", "payments", ["customer_id"])

    op.create_table(
        "disbursement_orders",
        sa.Column("id", sa.String(length=16), primary_key=True),
        sa.Column("contract_no", sa.String(length=24), nullable=False),
        sa.Column("maker", sa.String(length=64), nullable=False),
        sa.Column("checker", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reject_reason", sa.String(length=500), nullable=True),
        sa.Column("transaction_ref", sa.String(length=32), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
    )
    op.create_index("ix_disbursement_orders_contract_no", "disbursement_orders", ["contract_no"])

    op.create_table(
        "eod_runs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("contracts_processed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status_changes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("note", sa.String(length=1000), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("eod_runs")
    op.drop_index("ix_disbursement_orders_contract_no", table_name="disbursement_orders")
    op.drop_table("disbursement_orders")
    op.drop_index("ix_payments_customer_id", table_name="payments")
    op.drop_index("ix_payments_contract_no", table_name="payments")
    op.drop_table("payments")
    op.drop_index("ix_schedule_items_contract_no", table_name="schedule_items")
    op.drop_table("schedule_items")
    op.drop_index("ix_contracts_customer_id", table_name="contracts")
    op.drop_index("ix_contracts_application_id", table_name="contracts")
    op.drop_table("contracts")
