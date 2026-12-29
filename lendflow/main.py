"""Application entry point.

Assembles the modular monolith: configuration, the middleware stack (CORS, correlation, rate
limiting, idempotency), the shared error handlers, the background event relay, and the domain
routers. The ASGI app is exposed as ``app`` and declared as the entrypoint in ``pyproject.toml``.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy import text
from sqlmodel.ext.asyncio.session import AsyncSession as SQLModelAsyncSession

from lendflow.core import businessdate
from lendflow.core.config import get_settings
from lendflow.core.correlation import CorrelationMiddleware
from lendflow.core.db import create_all, dispose_engine, get_engine
from lendflow.core.errors import install_error_handlers
from lendflow.core.events import EventRelay
from lendflow.core.idempotency import IdempotencyMiddleware
from lendflow.core.ratelimit import limiter
from lendflow.daily import BusinessDayClock

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)

    # In development, create tables on boot so `fastapi dev` works against a fresh database.
    # Production relies on Alembic migrations and never auto-creates schema.
    if not settings.is_prod:
        await create_all()

    async with SQLModelAsyncSession(get_engine(), expire_on_commit=False) as session:
        await businessdate.init(session)

    relay = EventRelay()
    if settings.events_relay_enabled:
        relay.start()
    app.state.event_relay = relay
    clock = BusinessDayClock()
    if settings.business_date_follows_clock:
        clock.start()
    log.info("%s started (env=%s)", settings.service_name, settings.app_env)
    try:
        yield
    finally:
        await clock.stop()
        await relay.stop()
        await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="LendFlow API",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.state.limiter = limiter
    install_error_handlers(app)

    @app.exception_handler(RateLimitExceeded)
    async def _on_rate_limited(_: Any, __: RateLimitExceeded) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            content={"error": {"code": "RATE_LIMITED", "message": "Too many requests. Slow down."}},
        )

    # Innermost first; CORS added last so it is the outermost layer.
    app.add_middleware(IdempotencyMiddleware)
    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(CorrelationMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Correlation-Id", "Idempotent-Replay"],
    )

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        print("Health check called")
        return {
            "status": "ok",
            "service": settings.service_name,
            "businessDate": businessdate.today().isoformat(),
        }

    @app.get("/ready")
    async def readiness():
        try:
            async with get_engine().connect() as connection:
                await connection.execute(text("SELECT 1"))

            return {
                "status": "ok",
                "service": "Database connection established",
                "businessDate": businessdate.today().isoformat(),
            }

        except Exception:
            raise HTTPException(status_code=503, detail="Database unavailable") from None

    # Domain routers are included here as each phase lands:
    from lendflow.domains import customer, loan
    from lendflow.domains.banker.router import router as banker_router
    from lendflow.events import register_all

    app.include_router(customer.router)
    app.include_router(loan.router)
    app.include_router(banker_router)
    #   app.include_router(lab.router)  # Lab API not in scope

    # In-process event handlers (the replacement for Kafka consumers).
    register_all()

    return app


app = create_app()
