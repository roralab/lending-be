"""Writes and reads the audit trail; every banker and operations action lands here."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.models.decision_log import DecisionLog

SYSTEM = "system"

APPLICATION = "APPLICATION"
APPRAISAL = "APPRAISAL"
COLLATERAL = "COLLATERAL"
KYC_CASE = "KYC_CASE"
PAYMENT = "PAYMENT"


def record(
    session: AsyncSession,
    entity_type: str,
    entity_id: str,
    action: str,
    *,
    actor: str = SYSTEM,
    roles: list[str] | None = None,
    from_status: str | None = None,
    to_status: str | None = None,
    reason: str | None = None,
) -> None:
    """Add one line inside the caller's transaction. A blank note is stored as no note."""
    text = (reason or "").strip()
    session.add(
        DecisionLog(
            created_at=datetime.now(UTC),
            actor=actor,
            role=roles[0] if roles else SYSTEM,
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            from_status=from_status,
            to_status=to_status,
            reason=text[:1000] or None,
        )
    )


async def trail(session: AsyncSession, entity_ids: list[str]) -> list[DecisionLog]:
    """Everything recorded about these entities, oldest first."""
    if not entity_ids:
        return []
    rows = (
        await session.exec(
            select(DecisionLog)
            .where(col(DecisionLog.entity_id).in_(entity_ids))
            .order_by(col(DecisionLog.id))
        )
    ).all()
    return list(rows)


async def notes(session: AsyncSession, entity_type: str, entity_ids: list[str]) -> dict[str, str]:
    """The note left on each entity, for the ones that have one."""
    return {
        row.entity_id: row.reason
        for row in await trail(session, entity_ids)
        if row.entity_type == entity_type and row.reason
    }
