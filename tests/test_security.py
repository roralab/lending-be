"""Password hashing, JWT issue/verify, and role guards."""

from __future__ import annotations

import jwt
import pytest

from lendflow.core.config import get_settings
from lendflow.core.errors import ApiException
from lendflow.core.security import (
    Principal,
    Roles,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    require_roles,
    verify_password,
)


def test_password_hash_roundtrip() -> None:
    hashed = hash_password("S3cret-pass")
    assert hashed != "S3cret-pass"
    assert verify_password("S3cret-pass", hashed)
    assert not verify_password("wrong", hashed)


def test_access_token_roundtrip() -> None:
    token = create_access_token("CUS-1", [Roles.CUSTOMER])
    payload = decode_token(token, expected_type="access")
    assert payload["sub"] == "CUS-1"
    assert payload["roles"] == [Roles.CUSTOMER]
    assert payload["typ"] == "access"


def test_access_token_rejected_as_refresh() -> None:
    token = create_access_token("CUS-1", [Roles.CUSTOMER])
    with pytest.raises(ApiException):
        decode_token(token, expected_type="refresh")


def test_refresh_token_type() -> None:
    token = create_refresh_token("CUS-1", [Roles.CUSTOMER])
    assert decode_token(token, expected_type="refresh")["typ"] == "refresh"


def test_alg_none_is_rejected() -> None:
    # A token forged with alg=none must never verify.
    forged = jwt.encode(
        {
            "sub": "CUS-1",
            "roles": [Roles.ADMIN],
            "typ": "access",
            "iss": "lendflow",
            "aud": "lendflow-web",
        },
        key="",
        algorithm="none",
    )
    with pytest.raises(ApiException):
        decode_token(forged, expected_type="access")


def test_wrong_audience_is_rejected() -> None:
    settings = get_settings()
    token = jwt.encode(
        {
            "sub": "x",
            "roles": [],
            "typ": "access",
            "iss": settings.jwt_issuer,
            "aud": "someone-else",
            "iat": 0,
            "exp": 9999999999,
        },
        settings.resolved_jwt_secret(),
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(ApiException):
        decode_token(token, expected_type="access")


@pytest.mark.asyncio
async def test_require_roles_allows_and_denies() -> None:
    guard = require_roles(Roles.CREDIT_OFFICER, Roles.ADMIN)
    allowed = Principal(subject="B-1", roles=[Roles.ADMIN])
    assert await guard(allowed) is allowed

    denied = Principal(subject="C-1", roles=[Roles.CUSTOMER])
    with pytest.raises(ApiException) as exc:
        await guard(denied)
    assert exc.value.status_code == 403
