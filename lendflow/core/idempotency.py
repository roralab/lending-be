"""Idempotency middleware.

Every write request may carry an ``Idempotency-Key`` header. The first response for a key is
stored; sending the same key again returns that stored response instead of doing the work twice,
which makes double-submit safe and testable. Ported from the Java `idempotency/IdempotencyFilter`.
Only successful-ish responses (status < 500) are stored, so a transient failure can be retried.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import cast

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse

from lendflow.core.db import new_session
from lendflow.models.idempotency import IdempotencyRecord

log = logging.getLogger(__name__)

HEADER = "Idempotency-Key"
_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class IdempotencyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        key = request.headers.get(HEADER)
        if request.method not in _METHODS or not key:
            return await call_next(request)

        async with new_session() as session:
            existing = await session.get(IdempotencyRecord, key)
            if existing is not None:
                log.info("idempotent replay key=%s status=%s", key, existing.status_code)
                body = (existing.response_body or "").encode()
                headers = {"Idempotent-Replay": "true"}
                media = "application/json" if body else None
                return Response(
                    content=body,
                    status_code=existing.status_code,
                    headers=headers,
                    media_type=media,
                )

        # BaseHTTPMiddleware yields a streaming response; buffer it so the body can be stored.
        response = cast(StreamingResponse, await call_next(request))
        body_bytes = b""
        async for chunk in response.body_iterator:
            body_bytes += chunk.encode() if isinstance(chunk, str) else bytes(chunk)

        if response.status_code < 500:
            async with new_session() as session:
                try:
                    session.add(
                        IdempotencyRecord(
                            key=key,
                            method=request.method,
                            path=request.url.path,
                            status_code=response.status_code,
                            response_body=body_bytes.decode("utf-8", errors="replace"),
                            created_at=datetime.now(UTC),
                        )
                    )
                    await session.commit()
                except Exception as exc:
                    log.warning("could not store idempotency key %s: %s", key, exc)

        return Response(
            content=body_bytes,
            status_code=response.status_code,
            headers=dict(response.headers),
            media_type=response.media_type,
        )
