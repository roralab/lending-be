"""The one source of "today" for the whole system (design section 11).

Nothing reads the machine clock for a business decision, so tests about OTP validity, due dates and
overdue days are stable. Ported from the Java `businessdate/BusinessDateService`. Single-process
monolith: the current date is cached in the module after being loaded from `system_config`.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from lendflow.core.config import get_settings
from lendflow.models.system_config import SystemConfig

log = logging.getLogger(__name__)

KEY = "business_date"
ZONE = ZoneInfo("Asia/Ho_Chi_Minh")

_cached: date | None = None


async def init(session: AsyncSession) -> date:
    """Load the business date from storage, seeding it from config on first run."""
    global _cached
    row = await session.get(SystemConfig, KEY)
    if row is not None:
        _cached = date.fromisoformat(row.value)
    else:
        start = get_settings().business_date_initial or calendar_today()
        session.add(SystemConfig(key=KEY, value=start.isoformat()))
        await session.commit()
        _cached = start
    log.info("business date is %s", _cached)
    return _cached


def today() -> date:
    return _cached if _cached is not None else calendar_today()


def calendar_today() -> date:
    """The real date where the bank is. Only the daily clock compares the two."""
    return datetime.now(ZONE).date()


async def lock(session: AsyncSession) -> SystemConfig:
    """The stored date, held until the transaction ends so only one process can move it."""
    row = await session.get(SystemConfig, KEY, with_for_update=True)
    if row is None:
        row = SystemConfig(key=KEY, value=today().isoformat())
        session.add(row)
    return row


def remember(current: date) -> None:
    """Make ``current`` the date this process answers with."""
    global _cached
    _cached = current


async def apply(session: AsyncSession, new_date: date) -> bool:
    """Set the date and report whether it changed (the caller emits the system event)."""
    global _cached
    previous = today()
    if new_date == previous:
        return False
    row = await session.get(SystemConfig, KEY)
    if row is None:
        row = SystemConfig(key=KEY, value=new_date.isoformat())
        session.add(row)
    else:
        row.value = new_date.isoformat()
    await session.commit()
    _cached = new_date
    log.info("business date moved from %s to %s", previous, new_date)
    return True


def _reset_cache_for_tests() -> None:
    global _cached
    _cached = None
