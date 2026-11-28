"""Async database access.

One async SQLAlchemy engine for the whole monolith. Tuned for Neon serverless Postgres: TLS is
required, and when pointed at Neon's pooled endpoint (PgBouncer in transaction mode) prepared
statements are disabled and a NullPool is used, which is what PgBouncer transaction pooling needs.
SQLite (via aiosqlite) is supported for tests.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession as SQLModelAsyncSession

from lendflow.core.config import get_settings

# Models register their tables on this metadata. `import lendflow.models` must run before any
# create_all / Alembic autogenerate so every table is known.
metadata = SQLModel.metadata

_engine: AsyncEngine | None = None


def _build_engine(url: str) -> AsyncEngine:
    if url.startswith("sqlite"):
        # In-memory SQLite for tests: one shared connection so the schema persists across sessions.
        from sqlalchemy.pool import StaticPool

        return create_async_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

    connect_args: dict[str, object] = {}
    kwargs: dict[str, object] = {"pool_pre_ping": True}
    is_pooled = "-pooler" in url or "pgbouncer" in url
    if is_pooled:
        # PgBouncer transaction pooling cannot share server-side prepared statements.
        connect_args["statement_cache_size"] = 0
        kwargs["poolclass"] = NullPool
    return create_async_engine(url, connect_args=connect_args, **kwargs)


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = _build_engine(get_settings().database_url)
    return _engine


async def dispose_engine() -> None:
    global _engine
    if _engine is not None:
        await _engine.dispose()
        _engine = None


def new_session() -> SQLModelAsyncSession:
    """A fresh session bound to the engine, for background tasks, middleware and tests."""
    return SQLModelAsyncSession(get_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[SQLModelAsyncSession]:
    """Request-scoped session. Commits happen explicitly in services; this only cleans up.

    Typed as the SQLModel session so domain code can use ``session.exec(select(...))``; it is a
    subclass of SQLAlchemy's ``AsyncSession``, so anything typed against the base still accepts it.
    """
    async with new_session() as session:
        yield session


SessionDep = Annotated[SQLModelAsyncSession, Depends(get_session)]


async def create_all() -> None:
    """Create every known table. Used by tests; production uses Alembic migrations."""
    import lendflow.models  # noqa: F401  (import for table registration side effects)

    async with get_engine().begin() as conn:
        await conn.run_sync(metadata.create_all)
