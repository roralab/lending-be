"""In-process event dispatcher — the replacement for the Kafka relay.

A background task polls the outbox for committed, due rows and delivers each to every handler
registered for its event type. Delivery is at-least-once: each (handler, event_id) is recorded in
``processed_event`` so redelivery is a no-op, and each handler runs in its own transaction so one
failing handler neither blocks the others nor the dispatch loop. A row is marked published only
once all its handlers have been processed.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core.db import new_session
from lendflow.core.events.envelope import EventEnvelope
from lendflow.models.outbox import OutboxEntry
from lendflow.models.processed_event import ProcessedEvent

log = logging.getLogger(__name__)

Handler = Callable[[AsyncSession, EventEnvelope], Awaitable[None]]

_handlers: dict[str, list[tuple[str, Handler]]] = {}

_BATCH = 100
_POLL_SECONDS = 0.5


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


class EventRelay:
    """Owns the background poll loop; started and stopped by the app lifespan."""

    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()

    async def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                await dispatch_pending()
            except Exception:
                log.exception("event relay poll failed")
            # Wake early when asked to stop; otherwise sleep one poll interval.
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=_POLL_SECONDS)

    def start(self) -> None:
        if self._task is None:
            self._stop.clear()
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            await self._task
            self._task = None
