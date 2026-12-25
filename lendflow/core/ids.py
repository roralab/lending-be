"""Minting readable domain identifiers.

``CUS-000123``, ``APP-000456``, ``DOC-000045`` — a prefix and a six-digit, zero-padded counter.
Ported from the Java ``IdGenerator``. The counter is a row in ``id_sequence`` bumped inside the
caller's transaction, so an id is only handed out if the surrounding change commits.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# One statement, so two callers at the same moment never read the same value: the second waits for
# the first to commit. Reading the row and then writing it back handed out the same id twice.
_NEXT_VALUE = text(
    "INSERT INTO id_sequence (name, value) VALUES (:name, 1) "
    "ON CONFLICT (name) DO UPDATE SET value = id_sequence.value + 1 "
    "RETURNING value"
)


async def next_id(session: AsyncSession, prefix: str) -> str:
    """Return the next id for ``prefix`` (e.g. ``"CUS"`` -> ``"CUS-000123"``)."""
    connection = await session.connection()
    result = await connection.execute(_NEXT_VALUE, {"name": prefix.lower()})
    return f"{prefix}-{result.scalar_one():06d}"
