"""Outbox write + in-process dispatch, with at-least-once de-duplication."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlmodel import select

from lendflow.core import businessdate
from lendflow.core.db import new_session
from lendflow.core.events import Correlation, dispatch_pending, dispatcher, on, publish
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


@pytest.fixture
def skip_contracts():
    faults.set(FaultKeys.SCHEMA_V2_BREAKING, True)
    yield
    faults.set(FaultKeys.SCHEMA_V2_BREAKING, False)


@pytest_asyncio.fixture
async def relay(monkeypatch):
    """A running relay whose passes are counted, with the idle poll too long to help it."""
    passes: list[int] = []
    dispatch = dispatcher.dispatch_pending

    async def _counted() -> int:
        passes.append(1)
        return await dispatch()

    monkeypatch.setattr(dispatcher, "dispatch_pending", _counted)
    running = dispatcher.EventRelay()
    running.start()
    await asyncio.sleep(0.1)
    yield passes
    await asyncio.wait_for(running.stop(), timeout=2)


async def _publish(session, event_type: str = event_types.LOAN_REQUESTED) -> None:
    await publish(session, event_type, Correlation(application_id="APP-1"), {})


@pytest.mark.asyncio
async def test_relay_leaves_the_database_alone_when_idle(relay) -> None:
    await asyncio.sleep(1.2)
    assert len(relay) == 1  # the pass on startup, and nothing since


@pytest.mark.asyncio
async def test_commit_wakes_the_relay_and_chained_events_follow(relay, skip_contracts) -> None:
    done = asyncio.Event()

    @on(event_types.LOAN_REQUESTED, name="first")
    async def _first(session, _envelope) -> None:
        await _publish(session, event_types.LOAN_ASSESSED)

    @on(event_types.LOAN_ASSESSED, name="second")
    async def _second(_session, _envelope) -> None:
        done.set()

    async with new_session() as session:
        await _publish(session)
        await session.commit()
    await asyncio.wait_for(done.wait(), timeout=2)


@pytest.mark.asyncio
async def test_relay_waits_for_the_outer_commit(relay, skip_contracts) -> None:
    async with new_session() as session:
        async with session.begin_nested():
            await _publish(session)
        await asyncio.sleep(0.1)
        assert len(relay) == 1
        await session.commit()
    await asyncio.sleep(0.1)
    assert len(relay) > 1


@pytest.mark.asyncio
async def test_delayed_event_is_delivered_when_due(relay, skip_contracts) -> None:
    done = asyncio.Event()

    @on(event_types.LOAN_REQUESTED, name="delayed")
    async def _handle(_session, _envelope) -> None:
        done.set()

    async with new_session() as session:
        await _publish(session)
        row = next(entry for entry in session.new if isinstance(entry, OutboxEntry))
        row.publish_after = datetime.now(UTC) + timedelta(seconds=0.5)
        await session.commit()
    await asyncio.sleep(0.2)
    assert not done.is_set()
    await asyncio.wait_for(done.wait(), timeout=2)


@pytest.mark.asyncio
async def test_failed_handler_is_retried_with_backoff(relay, skip_contracts) -> None:
    attempts: list[int] = []
    done = asyncio.Event()

    @on(event_types.LOAN_REQUESTED, name="flaky")
    async def _handle(_session, _envelope) -> None:
        attempts.append(1)
        if len(attempts) < 2:
            raise RuntimeError("not yet")
        done.set()

    async with new_session() as session:
        await _publish(session)
        await session.commit()
    await asyncio.sleep(0.3)
    assert len(attempts) == 1  # not hammered
    await asyncio.wait_for(done.wait(), timeout=3)
