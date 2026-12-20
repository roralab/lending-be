"""In-process event dispatcher — the replacement for the Kafka relay.

A background task reads committed, due rows from the outbox and delivers each to every handler
registered for its event type. It runs when a transaction that published an event commits, not on
a short timer: a serverless Postgres (Neon) only suspends, and stops billing compute, after some
minutes without a query. Delivery is at-least-once: each (handler, event_id) is recorded in
``processed_event`` so redelivery is a no-op, and each handler runs in its own transaction so one
failing handler neither blocks the others nor the dispatch loop. A row is marked published only
once all its handlers have been processed.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core.config import get_settings
from lendflow.core.db import new_session
from lendflow.core.events.envelope import EventEnvelope
from lendflow.models.outbox import OutboxEntry
from lendflow.models.processed_event import ProcessedEvent

log = logging.getLogger(__name__)

Handler = Callable[[AsyncSession, EventEnvelope], Awaitable[None]]

_handlers: dict[str, list[tuple[str, Handler]]] = {}

_BATCH = 100
# The first wait after a pass that could not deliver what was due; it doubles up to the idle poll.
_RETRY_SECONDS = 1.0

# One wake-up flag per running relay. See `notify`.
_wakeups: set[asyncio.Event] = set()


def notify() -> None:
    """Tell every running relay that the outbox has new committed rows."""
    for wakeup in _wakeups:
        wakeup.set()


def on(event_type: str, name: str) -> Callable[[Handler], Handler]:
    """Register a handler for an event type. ``name`` identifies it for de-duplication."""

    def decorator(handler: Handler) -> Handler:
        _handlers.setdefault(event_type, []).append((name, handler))
        return handler

    return decorator


def clear_handlers() -> None:
    _handlers.clear()


async def _deliver_one(name: str, handler: Handler, envelope: EventEnvelope) -> None:
    """Run a single handler in its own transaction, skipping if already processed."""
    async with new_session() as session:
        already = await session.get(ProcessedEvent, (name, envelope.event_id))
        if already is not None:
            return
        await handler(session, envelope)
        session.add(
            ProcessedEvent(handler=name, event_id=envelope.event_id, processed_at=datetime.now(UTC))
        )
        await session.commit()


async def dispatch_pending() -> int:
    """Deliver all due, unpublished outbox rows once; return how many were marked published."""
    async with new_session() as session:
        now = datetime.now(UTC)
        rows = (
            await session.exec(
                select(OutboxEntry)
                .where(col(OutboxEntry.published_at).is_(None))
                .where(col(OutboxEntry.publish_after) <= now)
                .order_by(col(OutboxEntry.id))
                .limit(_BATCH)
            )
        ).all()

        published = 0
        for row in rows:
            envelope = EventEnvelope.model_validate(row.envelope)
            handlers = _handlers.get(row.event_type, [])
            failed = False
            for name, handler in handlers:
                try:
                    await _deliver_one(name, handler, envelope)
                except Exception as exc:
                    failed = True
                    row.attempts += 1
                    row.last_error = str(exc)[:1000]
                    log.warning("handler %s failed for %s: %s", name, row.event_type, exc)
                    break
            if not failed:
                row.published_at = datetime.now(UTC)
                row.last_error = None
                published += 1
            session.add(row)
        await session.commit()
        return published


async def _seconds_until_next() -> float:
    """How long until the next unpublished row is due: 0 when one already is, inf when none."""
    async with new_session() as session:
        due = (
            await session.exec(
                select(func.min(OutboxEntry.publish_after)).where(
                    col(OutboxEntry.published_at).is_(None)
                )
            )
        ).one()
    if due is None:
        return math.inf
    if due.tzinfo is None:  # SQLite drops the timezone; what is stored is UTC.
        due = due.replace(tzinfo=UTC)
    return max(0.0, (due - datetime.now(UTC)).total_seconds())


class EventRelay:
    """Owns the background relay loop; started and stopped by the app lifespan.

    Between passes it sleeps until `notify` is called, the next delayed row is due, or the idle
    poll elapses. The idle poll is only a safety net for rows this process was not told about.
    """

    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._stopping = False
        self._wakeup = asyncio.Event()

    async def _loop(self) -> None:
        idle = get_settings().events_idle_poll_seconds
        retry = _RETRY_SECONDS
        while not self._stopping:
            # Cleared before reading, so an event committed during the pass triggers another one.
            self._wakeup.clear()
            wait = 0.0
            try:
                if await dispatch_pending():
                    # Handlers may have published more, and the batch may have been full.
                    retry = _RETRY_SECONDS
                    continue
                wait = await _seconds_until_next()
            except Exception:
                log.exception("event relay pass failed")
            if wait <= 0:
                # Something is due but was not delivered, or the database did not answer.
                wait, retry = retry, min(retry * 2, idle)
            else:
                retry = _RETRY_SECONDS
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wakeup.wait(), timeout=min(wait, idle))

    def start(self) -> None:
        if self._task is None:
            self._stopping = False
            _wakeups.add(self._wakeup)
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stopping = True
        self._wakeup.set()
        _wakeups.discard(self._wakeup)
        if self._task is not None:
            await self._task
            self._task = None
