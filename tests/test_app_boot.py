"""The real application lifespan starts and stops cleanly (create schema, init business date)."""

from __future__ import annotations

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient

from lendflow.main import app


@pytest.mark.asyncio
async def test_lifespan_boots_and_serves_health() -> None:
    async with LifespanManager(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as http:
            response = await http.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
