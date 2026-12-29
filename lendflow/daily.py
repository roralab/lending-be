"""Moves the business date with the calendar and runs the end of day for every new date.

The date and everything that depends on it change in one transaction, one day at a time, so a crash
or a deployment in between never skips a day or charges one twice. After downtime the missed days
are caught up in order. With several copies of the service running, the row lock lets one of them
do the work and the others only pick up the new date.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import date, timedelta

from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import businessdate
from lendflow.core.db import new_session
from lendflow.core.events import Correlation, publish
from lendflow.core.events import types as event_types
from lendflow.domains.banker import applications, appraisals
from lendflow.domains.customer import drafts
from lendflow.domains.loan import eod

log = logging.getLogger(__name__)

# How often the clock is compared with the date. This reads no database until the day has changed.
_CHECK_SECONDS = 60.0
_RETRY_SECONDS = 300.0


async def run_jobs(session: AsyncSession, today: date) -> None:
    """Everything that happens because a day has passed, inside the caller's transaction."""
    await eod.process(session, today)
    offers = await applications.expire_offers(session, today)
    valuations = await appraisals.expire(session, today)
    forms = await drafts.expire(session, today)
    log.info(
        "business date %s: %d offers, %d valuations and %d saved forms expired",
        today,
        offers,
        valuations,
        forms,
    )


async def _advance_one_day(target: date) -> bool:
    """Move the date one day closer to ``target``; False when it is already there."""
    async with new_session() as session:
        row = await businessdate.lock(session)
        stored = date.fromisoformat(row.value)
        if stored >= target:
            businessdate.remember(stored)
            return False
        today = stored + timedelta(days=1)
        row.value = today.isoformat()
        session.add(row)
        # The jobs and the events they publish read the date, so it has to be the new one already.
        businessdate.remember(today)
        try:
            await run_jobs(session, today)
            await publish(
                session,
                event_types.SYSTEM_BUSINESS_DATE_CHANGED,
                Correlation(),
                {
                    "businessDate": today.isoformat(),
                    "previousBusinessDate": stored.isoformat(),
                    "changedBy": "system",
                },
            )
            await session.commit()
        except BaseException:
            businessdate.remember(stored)
            raise
        return True


async def move_to(target: date) -> int:
    """Move the business date forward to ``target``, day by day; return how many days moved."""
    days = 0
    while await _advance_one_day(target):
        days += 1
    if days:
        log.info("business date moved %d day(s) to %s", days, businessdate.today())
    return days


class BusinessDayClock:
    """Owns the background loop; started and stopped by the app lifespan."""

    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()

    async def _loop(self) -> None:
        prepared = False
        while not self._stop.is_set():
            wait = _CHECK_SECONDS
            try:
                if not prepared:
                    async with new_session() as session:
                        await appraisals.open_missing(session)
                        await session.commit()
                    prepared = True
                target = businessdate.calendar_today()
                if businessdate.today() < target:
                    await move_to(target)
            except Exception:
                log.exception("the end of day did not finish; it will be tried again")
                wait = _RETRY_SECONDS
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=wait)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            await self._task
            self._task = None
