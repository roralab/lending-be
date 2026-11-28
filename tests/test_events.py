"""Outbox write + in-process dispatch, with at-least-once de-duplication."""

from __future__ import annotations

import pytest
from sqlmodel import select

from lendflow.core import businessdate
from lendflow.core.db import new_session
from lendflow.core.events import Correlation, dispatch_pending, on, publish
from lendflow.core.events import types as event_types
from lendflow.core.events.envelope import EventEnvelope
from lendflow.core.faults import FaultKeys, faults
from lendflow.models.outbox import OutboxEntry


@pytest.mark.asyncio
async def test_publish_then_dispatch_runs_handler_once() -> None:
    seen: list[str] = []

    @on(event_types.LOAN_REQUESTED, name="test-handler")
    async def _handle(_session, envelope: EventEnvelope) -> None:
        seen.append(envelope.event_id)

    # Skip contract validation for this synthetic payload via the lab fault.
    faults.set(FaultKeys.SCHEMA_V2_BREAKING, True)
    try:
        async with new_session() as session:
            envelope = await publish(
                session,
                event_types.LOAN_REQUESTED,
                Correlation(customer_id="CUS-1", application_id="APP-1"),
                {"applicationId": "APP-1"},
            )
            await session.commit()

        # The envelope is stamped with the business date and producer.
        assert envelope.business_date == businessdate.today()

        published = await dispatch_pending()
        assert published == 1
        assert seen == [envelope.event_id]

        # A second dispatch is a no-op: the row is published and the handler de-duplicated.
        assert await dispatch_pending() == 0
        assert seen == [envelope.event_id]

        async with new_session() as session:
            row = (
                await session.exec(
                    select(OutboxEntry).where(OutboxEntry.event_id == envelope.event_id)
                )
            ).one()
            assert row.published_at is not None
    finally:
        faults.set(FaultKeys.SCHEMA_V2_BREAKING, False)


@pytest.mark.asyncio
async def test_publish_rejects_payload_breaking_its_contract() -> None:
    # loan.requested requires applicationId/product/amount/termMonths/purpose; an empty payload
    # must be refused at publish time (the producer validates its own payload).
    with pytest.raises(ValueError):
        async with new_session() as session:
            await publish(
                session,
                event_types.LOAN_REQUESTED,
                Correlation(application_id="APP-1"),
                {},
            )
