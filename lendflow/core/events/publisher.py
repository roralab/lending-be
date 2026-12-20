"""Writes an event into the outbox inside the caller's transaction.

Nothing is dispatched until that transaction commits, so an event is never visible for a change
that rolled back, and never lost for a change that committed. The commit itself wakes the relay.
Ported from the Java `outbox/EventPublisher`.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from lendflow.core import businessdate
from lendflow.core.config import get_settings
from lendflow.core.events import schemas, types
from lendflow.core.events.dispatcher import notify
from lendflow.core.events.envelope import Correlation, EventEnvelope
from lendflow.core.faults import FaultKeys, faults
from lendflow.models.outbox import OutboxEntry

log = logging.getLogger(__name__)

# Marks a session whose open transaction has written to the outbox.
_PUBLISHED = "lendflow.outbox_published"


@event.listens_for(Session, "after_commit")
def _wake_relay(session: Session) -> None:
    # Also fires when a savepoint is released, which makes nothing visible to the relay yet.
    if not session.in_nested_transaction() and session.info.pop(_PUBLISHED, False):
        notify()


async def publish(
    session: AsyncSession, event_type: str, correlation: Correlation, payload: dict[str, Any]
) -> EventEnvelope:
    """Queue an event. The caller is responsible for committing its own transaction."""
    envelope = EventEnvelope(
        event_type=event_type,
        business_date=businessdate.today(),
        producer=get_settings().service_name,
        correlation=correlation,
        payload=payload,
    )

    # A producer checks its own payload before publishing. The schema-breaking fault stands for a
    # developer who renamed a field and shipped without running the contract check.
    if not faults.enabled(FaultKeys.SCHEMA_V2_BREAKING):
        problems = schemas.check(event_type, payload)
        if problems:
            raise ValueError(f"Event {event_type} does not match its contract: {problems}")

    now = datetime.now(UTC)
    publish_after = now + timedelta(seconds=30) if faults.enabled(FaultKeys.EVENT_DELAY) else now

    session.add(
        OutboxEntry(
            event_id=envelope.event_id,
            event_type=event_type,
            topic=types.topic_for(event_type),
            message_key=correlation.message_key,
            envelope=envelope.to_json_dict(),
            created_at=now,
            publish_after=publish_after,
        )
    )
    session.info[_PUBLISHED] = True
    log.info(
        "event queued type=%s eventId=%s customerId=%s applicationId=%s contractNo=%s",
        event_type,
        envelope.event_id,
        correlation.customer_id,
        correlation.application_id,
        correlation.contract_no,
    )
    return envelope
