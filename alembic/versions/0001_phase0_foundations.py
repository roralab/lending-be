"""Phase 0 foundations: outbox, idempotency, system_config, processed_event.

Revision ID: 0001_phase0
Revises:
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_phase0"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "system_config",
        sa.Column("key", sa.String(length=64), primary_key=True),
        sa.Column("value", sa.String(length=255), nullable=False),
    )

    op.create_table(
        "outbox",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("topic", sa.String(length=64), nullable=False),
        sa.Column("message_key", sa.String(length=64), nullable=True),
        sa.Column("envelope", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("publish_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.String(length=1000), nullable=True),
    )
    op.create_unique_constraint("uq_outbox_event_id", "outbox", ["event_id"])
    op.create_index("ix_outbox_event_id", "outbox", ["event_id"])
    op.create_index("ix_outbox_publish_after", "outbox", ["publish_after"])
    # The relay polls for undelivered, due rows; index that predicate directly.
    op.create_index(
        "ix_outbox_unpublished",
        "outbox",
        ["publish_after"],
        postgresql_where=sa.text("published_at IS NULL"),
    )

    op.create_table(
        "idempotency",
        sa.Column("key", sa.String(length=200), primary_key=True),
        sa.Column("method", sa.String(length=10), nullable=False),
        sa.Column("path", sa.String(length=500), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("response_body", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "processed_event",
        sa.Column("handler", sa.String(length=128), primary_key=True),
        sa.Column("event_id", sa.String(length=64), primary_key=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("processed_event")
    op.drop_table("idempotency")
    op.drop_index("ix_outbox_unpublished", table_name="outbox")
    op.drop_index("ix_outbox_publish_after", table_name="outbox")
    op.drop_index("ix_outbox_event_id", table_name="outbox")
    op.drop_constraint("uq_outbox_event_id", "outbox", type_="unique")
    op.drop_table("outbox")
    op.drop_table("system_config")
