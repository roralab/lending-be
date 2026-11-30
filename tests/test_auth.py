"""Registration, OTP and sign-in (design sections 6.1, 7.1).

Tests run with ``OTP_MODE=fixed`` (see conftest), so the known code is always ``123456``.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

PHONE = "0912345678"
EMAIL = "borrower@example.com"
PASSWORD = "Password1"
CODE = "123456"


async def _register(client: AsyncClient, phone: str = PHONE) -> dict:
    response = await client.post(
        "/api/auth/register",
        json={"phone": phone, "email": EMAIL, "password": PASSWORD, "acceptTerms": True},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _verified_token(client: AsyncClient, phone: str = PHONE) -> str:
    challenge = await _register(client, phone)
    verify = await client.post(
        "/api/auth/otp/verify", json={"challengeId": challenge["challengeId"], "code": CODE}
    )
    assert verify.status_code == 200, verify.text
    token = await client.post("/api/auth/token", json={"phone": phone, "password": PASSWORD})
    assert token.status_code == 200, token.text
    return token.json()["accessToken"]


@pytest.mark.asyncio
async def test_register_returns_challenge(client: AsyncClient):
    body = await _register(client)
    assert body["challengeId"].startswith("OTP-")
    assert body["maskedPhone"] == "091****678"
    assert body["code"] == CODE  # fixed mode exposes the code
    assert body["resendsLeft"] == 3
    assert body["autoVerify"] is False
    assert body["expiresInSeconds"] <= 120


@pytest.mark.asyncio
async def test_otp_settings(client: AsyncClient):
    body = (await client.get("/api/auth/otp-settings")).json()
    assert body == {"mode": "fixed", "code": CODE, "autoVerify": False}


@pytest.mark.asyncio
async def test_register_validation_errors(client: AsyncClient):
    response = await client.post(
        "/api/auth/register",
        json={"phone": "123", "email": "nope", "password": "weak", "acceptTerms": False},
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION"
    assert set(error["fields"]) == {"phone", "email", "password", "acceptTerms"}


@pytest.mark.asyncio
async def test_register_duplicate_phone_once_verified(client: AsyncClient):
    await _verified_token(client)
    response = await client.post(
        "/api/auth/register",
        json={"phone": PHONE, "email": EMAIL, "password": PASSWORD, "acceptTerms": True},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PHONE_TAKEN"


@pytest.mark.asyncio
async def test_verify_wrong_code_counts_down(client: AsyncClient):
    challenge = await _register(client)
    response = await client.post(
        "/api/auth/otp/verify", json={"challengeId": challenge["challengeId"], "code": "000000"}
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "OTP_INVALID"
    assert "4 attempts left" in error["message"]


@pytest.mark.asyncio
async def test_verify_locks_after_five_wrong(client: AsyncClient):
    challenge = await _register(client)
    cid = challenge["challengeId"]
    for _ in range(4):
        await client.post("/api/auth/otp/verify", json={"challengeId": cid, "code": "000000"})
    locked = await client.post("/api/auth/otp/verify", json={"challengeId": cid, "code": "000000"})
    assert locked.status_code == 423
    assert locked.json()["error"]["code"] == "OTP_LOCKED"


@pytest.mark.asyncio
async def test_bad_code_format_is_422(client: AsyncClient):
    challenge = await _register(client)
    response = await client.post(
        "/api/auth/otp/verify", json={"challengeId": challenge["challengeId"], "code": "12"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "OTP_FORMAT"


@pytest.mark.asyncio
async def test_token_right_after_register(client: AsyncClient):
    # Signing in needs only valid credentials; OTP verification is not a prerequisite.
    await _register(client)
    response = await client.post("/api/auth/token", json={"phone": PHONE, "password": PASSWORD})
    assert response.status_code == 200, response.text
    assert response.json()["accessToken"]


@pytest.mark.asyncio
async def test_token_wrong_password(client: AsyncClient):
    await _verified_token(client)
    response = await client.post("/api/auth/token", json={"phone": PHONE, "password": "Wrong1234"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"


@pytest.mark.asyncio
async def test_me_requires_auth(client: AsyncClient):
    assert (await client.get("/api/me")).status_code == 401


@pytest.mark.asyncio
async def test_me_after_sign_in(client: AsyncClient):
    access = await _verified_token(client)
    response = await client.get("/api/me", headers={"Authorization": f"Bearer {access}"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["phone"] == PHONE
    assert body["onboardingStatus"] == "PHONE_VERIFIED"
    assert body["fullName"] is None
    assert body["businessDate"] == "2026-11-15"
    assert body["unreadNotifications"] == 0


@pytest.mark.asyncio
async def test_resend_too_soon(client: AsyncClient):
    challenge = await _register(client)
    response = await client.post(
        "/api/auth/otp/resend", json={"challengeId": challenge["challengeId"]}
    )
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "OTP_RESEND_TOO_SOON"
