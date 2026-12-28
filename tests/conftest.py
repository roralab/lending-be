"""Test configuration and fixtures.

Environment is set before any application module is imported so cached settings read test values:
an in-memory SQLite database, a fixed JWT secret, local file storage in a temp dir, and the
background event relay disabled (tests drive dispatch explicitly for determinism).
"""

from __future__ import annotations

import os
import tempfile

_STORAGE_DIR = tempfile.mkdtemp(prefix="lendflow-test-storage-")

os.environ.setdefault("APP_ENV", "dev")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite://")
os.environ.setdefault("JWT_SECRET", "test-secret-do-not-use-in-prod-0123456789")
os.environ.setdefault("JWT_ISSUER", "lendflow")
os.environ.setdefault("JWT_AUDIENCE", "lendflow-web")
os.environ.setdefault("BUSINESS_DATE_INITIAL", "2026-11-15")
os.environ.setdefault("STORAGE_MODE", "local")
os.environ.setdefault("STORAGE_DIR", _STORAGE_DIR)
os.environ.setdefault("OTP_MODE", "fixed")
os.environ.setdefault("OTP_CODE", "123456")
os.environ.setdefault("STAFF_PASSWORD", "Lendflow1")
os.environ.setdefault("EVENTS_RELAY_ENABLED", "false")
os.environ.setdefault("BUSINESS_DATE_FOLLOWS_CLOCK", "false")

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from lendflow.core import businessdate, db, storage  # noqa: E402
from lendflow.core.events import dispatcher  # noqa: E402
from lendflow.core.ratelimit import limiter  # noqa: E402


@pytest_asyncio.fixture(autouse=True)
async def fresh_state():
    """Give each test an empty in-memory database and reset process-wide caches."""
    await db.dispose_engine()
    businessdate._reset_cache_for_tests()
    storage._reset_store_for_tests()
    dispatcher.clear_handlers()
    limiter.reset()

    await db.create_all()
    async with db.new_session() as session:
        await businessdate.init(session)
    yield
    await db.dispose_engine()


@pytest_asyncio.fixture
async def client():
    from lendflow.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
