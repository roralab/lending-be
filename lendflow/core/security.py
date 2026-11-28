"""Authentication and authorization.

Native JWT (replacing Keycloak): argon2 password hashing, short-lived signed access tokens plus
longer-lived refresh tokens, and role dependencies. The signing algorithm is pinned on decode so
the ``alg: none`` downgrade attack is impossible; issuer, audience and expiry are all verified.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from lendflow.core.config import Settings, get_settings
from lendflow.core.errors import ApiException
from lendflow.core.messages import msg

TokenType = Literal["access", "refresh"]


class Roles:
    """The eight roles of design section 2, plus the service-to-service role."""

    CUSTOMER = "customer"
    KYC_OFFICER = "kyc_officer"
    CREDIT_OFFICER = "credit_officer"
    CREDIT_MANAGER = "credit_manager"
    OPS_MAKER = "ops_maker"
    OPS_CHECKER = "ops_checker"
    APPRAISER = "appraiser"
    ADMIN = "admin"
    SERVICE = "service"


_hasher = PasswordHasher()


def hash_password(plain: str) -> str:
    return _hasher.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, plain)
    except Argon2Error:
        return False


def needs_rehash(hashed: str) -> bool:
    return _hasher.check_needs_rehash(hashed)


def _encode(
    subject: str,
    roles: list[str],
    token_type: TokenType,
    ttl: timedelta,
    settings: Settings,
    extra: dict[str, Any] | None = None,
) -> str:
    now = datetime.now(UTC)
    claims: dict[str, Any] = {
        "sub": subject,
        "roles": roles,
        "typ": token_type,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "exp": now + ttl,
    }
    if extra:
        claims.update(extra)
    return jwt.encode(claims, settings.resolved_jwt_secret(), algorithm=settings.jwt_algorithm)


def create_access_token(
    subject: str,
    roles: list[str],
    extra: dict[str, Any] | None = None,
    settings: Settings | None = None,
) -> str:
    settings = settings or get_settings()
    return _encode(
        subject,
        roles,
        "access",
        timedelta(minutes=settings.access_token_ttl_minutes),
        settings,
        extra,
    )


def create_refresh_token(subject: str, roles: list[str], settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    return _encode(
        subject, roles, "refresh", timedelta(days=settings.refresh_token_ttl_days), settings
    )


def decode_token(
    token: str, expected_type: TokenType | None = None, settings: Settings | None = None
) -> dict[str, Any]:
    settings = settings or get_settings()
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            settings.resolved_jwt_secret(),
            algorithms=[settings.jwt_algorithm],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise ApiException(401, "UNAUTHORIZED", msg("UNAUTHORIZED")) from exc
    if expected_type is not None and payload.get("typ") != expected_type:
        raise ApiException(401, "UNAUTHORIZED", msg("UNAUTHORIZED"))
    return payload


@dataclass(slots=True)
class Principal:
    """The authenticated caller, derived from a verified access token."""

    subject: str
    roles: list[str] = field(default_factory=list)
    claims: dict[str, Any] = field(default_factory=dict)

    def has_any(self, *roles: str) -> bool:
        return any(role in self.roles for role in roles)


_bearer = HTTPBearer(auto_error=False)
BearerDep = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


async def get_current_principal(credentials: BearerDep) -> Principal:
    if credentials is None or not credentials.credentials:
        raise ApiException(401, "UNAUTHORIZED", msg("UNAUTHORIZED"))
    payload = decode_token(credentials.credentials, expected_type="access")
    roles = payload.get("roles") or []
    if not isinstance(roles, list):
        roles = []
    return Principal(subject=str(payload["sub"]), roles=list(roles), claims=payload)


CurrentUser = Annotated[Principal, Depends(get_current_principal)]


def require_roles(*required: str) -> Callable[[Principal], Awaitable[Principal]]:
    """Dependency factory: allow the request only if the caller has one of ``required`` roles.

    Usable both as a router guard (``dependencies=[Depends(require_roles(Roles.ADMIN))]``) and as
    an injected value (``user: Annotated[Principal, Depends(require_roles(Roles.CUSTOMER))]``).
    """

    async def _guard(principal: CurrentUser) -> Principal:
        if not principal.has_any(*required):
            raise ApiException(403, "FORBIDDEN", msg("FORBIDDEN"))
        return principal

    return _guard
