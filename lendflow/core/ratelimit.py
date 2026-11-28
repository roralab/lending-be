"""Rate limiting.

A first line of defence against brute force and crude denial-of-service: a per-client request
budget, with a tighter budget on authentication endpoints where guessing is the risk. Built on
slowapi (a token bucket keyed by client IP). For a single process the in-memory store is enough;
point ``storage_uri`` at Redis when running more than one instance.

Body-size limits for uploads are enforced separately, at the route, via FastAPI's file handling.
"""

from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

from lendflow.core.config import get_settings


def _key(request) -> str:
    # Prefer the real client IP behind a proxy, falling back to the socket address.
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return get_remote_address(request)


limiter = Limiter(
    key_func=_key,
    default_limits=[get_settings().rate_limit_default],
    headers_enabled=True,
)


def auth_limit() -> str:
    """The stricter limit string for authentication endpoints, e.g. ``10/minute``."""
    return get_settings().rate_limit_auth
