"""The idempotency middleware replays the first response for a repeated key."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from lendflow.core.idempotency import HEADER, IdempotencyMiddleware


def _counter_app() -> tuple[FastAPI, dict[str, int]]:
    state = {"calls": 0}
    app = FastAPI()
    app.add_middleware(IdempotencyMiddleware)

    @app.post("/do")
    async def do() -> dict[str, int]:
        state["calls"] += 1
        return {"calls": state["calls"]}

    return app, state


@pytest.mark.asyncio
async def test_same_key_replays_without_rerunning() -> None:
    app, state = _counter_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        first = await http.post("/do", headers={HEADER: "key-1"})
        second = await http.post("/do", headers={HEADER: "key-1"})

    assert first.json() == {"calls": 1}
    assert second.json() == {"calls": 1}
    assert second.headers.get("Idempotent-Replay") == "true"
    assert state["calls"] == 1


@pytest.mark.asyncio
async def test_different_keys_run_independently() -> None:
    app, state = _counter_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        await http.post("/do", headers={HEADER: "key-a"})
        await http.post("/do", headers={HEADER: "key-b"})
    assert state["calls"] == 2


@pytest.mark.asyncio
async def test_no_key_is_not_tracked() -> None:
    app, state = _counter_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        await http.post("/do")
        await http.post("/do")
    assert state["calls"] == 2
