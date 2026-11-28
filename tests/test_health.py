"""The app boots and answers health, with the shared error shape on failures."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from lendflow.core.correlation import HEADER


@pytest.mark.asyncio
async def test_health_reports_business_date(client: AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["businessDate"] == "2026-11-15"


@pytest.mark.asyncio
async def test_correlation_header_is_echoed(client: AsyncClient) -> None:
    response = await client.get("/health", headers={HEADER: "corr-123"})
    assert response.headers[HEADER] == "corr-123"


@pytest.mark.asyncio
async def test_unknown_route_uses_error_shape(client: AsyncClient) -> None:
    response = await client.get("/nope")
    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "NOT_FOUND", "message": "We could not find what you asked for."}
    }
