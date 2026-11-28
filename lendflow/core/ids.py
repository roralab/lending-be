"""Minting readable domain identifiers.

``CUS-000123``, ``APP-000456``, ``DOC-000045`` — a prefix and a six-digit, zero-padded counter.
Ported from the Java ``IdGenerator``. The counter is a row in ``id_sequence`` bumped inside the
caller's transaction, so an id is only handed out if the surrounding change commits.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from lendflow.models.ids import IdSequence


async def next_id(session: AsyncSession, prefix: str) -> str:
    """Return the next id for ``prefix`` (e.g. ``"CUS"`` -> ``"CUS-000123"``)."""
    name = prefix.lower()
    row = await session.get(IdSequence, name)
    if row is None:
        row = IdSequence(name=name, value=0)
        session.add(row)
    row.value += 1
    await session.flush()
    return f"{prefix}-{row.value:06d}"
