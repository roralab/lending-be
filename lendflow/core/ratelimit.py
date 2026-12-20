"""Rate limiting.

A first line of defence against brute force and crude denial-of-service: a per-client request
budget, with a tighter one on failed sign-ins, where guessing is the risk. Built on
slowapi (a token bucket keyed by client IP). For a single process the in-memory store is enough;
point ``storage_uri`` at Redis when running more than one instance.

Body-size limits for uploads are enforced separately, at the route, via FastAPI's file handling.
"""

from __future__ import annotations

from limits import parse
from slowapi import Limiter
from slowapi.util import get_remote_address

from lendflow.core.config import get_settings
from lendflow.core.errors import ApiException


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


def require_sign_in_budget(account: str) -> None:
    """Refuse a sign-in to an account that has just failed ``RATE_LIMIT_AUTH`` times.

    Counted per account rather than per address: an address arrives in a header the caller can
    write, so it would not stop anyone guessing. Only failures count, so signing in normally is
    never limited.
    """
    if not limiter.limiter.test(_sign_in_limit(), "sign-in", account):
        raise ApiException(
            429, "RATE_LIMITED", "Too many failed sign-ins. Wait a minute and try again."
        )


def record_failed_sign_in(account: str) -> None:
    limiter.limiter.hit(_sign_in_limit(), "sign-in", account)


def _sign_in_limit():
    return parse(get_settings().rate_limit_auth)
