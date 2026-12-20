"""Verifying the mobile number after signing in, for a customer who left registration early."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlmodel import select

from lendflow.core.db import new_session
from lendflow.models.otp import OtpChallenge

PHONE = "0900005001"
PASSWORD = "Password1"
CODE = "123456"
URL = "/api/me/phone-verification"


async def _registered(client: AsyncClient) -> tuple[dict[str, str], str]:
    """Registered and signed in, code never entered; returns (headers, challengeId)."""
    created = await client.post(
        "/api/auth/register",
        json={"phone": PHONE, "email": "a@b.com", "password": PASSWORD, "acceptTerms": True},
    )
    token = await client.post("/api/auth/token", json={"phone": PHONE, "password": PASSWORD})
    headers = {"Authorization": f"Bearer {token.json()['accessToken']}"}
    return headers, created.json()["challengeId"]


async def _age(seconds: int, **changes) -> None:
    async with new_session() as session:
        challenge = (await session.exec(select(OtpChallenge))).one()
        challenge.sent_at = datetime.now(UTC) - timedelta(seconds=seconds)
        challenge.expires_at = challenge.sent_at + timedelta(seconds=120)
        for name, value in changes.items():
            setattr(challenge, name, value)
        session.add(challenge)
        await session.commit()


@pytest.mark.asyncio
async def test_unverified_customer_verifies_after_signing_in(client: AsyncClient):
    headers, first = await _registered(client)
    await _age(3600)  # came back an hour later: the first code is long expired

    sent = await client.post(URL, headers=headers)
    assert sent.status_code == 200, sent.text
    assert sent.json()["challengeId"] == first
    assert sent.json()["expiresInSeconds"] > 100

    done = await client.post("/api/auth/otp/verify", json={"challengeId": first, "code": CODE})
    assert done.status_code == 200, done.text
    me = await client.get("/api/me", headers=headers)
    assert me.json()["onboardingStatus"] == "PHONE_VERIFIED"

    again = await client.post(URL, headers=headers)
    assert again.status_code == 409


@pytest.mark.asyncio
async def test_asking_again_at_once_sends_nothing_new(client: AsyncClient):
    headers, first = await _registered(client)
    for _ in range(3):
        sent = await client.post(URL, headers=headers)
        assert sent.status_code == 200
        assert sent.json()["challengeId"] == first
        assert sent.json()["resendsLeft"] == 3  # only the registration code has been sent


@pytest.mark.asyncio
async def test_asking_here_does_not_get_around_the_limits(client: AsyncClient):
    headers, _ = await _registered(client)
    now = int(datetime.now(UTC).timestamp() * 1000)
    await _age(61, send_times=[now] * 4)
    assert (await client.post(URL, headers=headers)).json()["error"]["code"] == "OTP_RESEND_LIMIT"

    await _age(61, locked_until=datetime.now(UTC) + timedelta(minutes=30))
    assert (await client.post(URL, headers=headers)).json()["error"]["code"] == "OTP_LOCKED"


@pytest.mark.asyncio
async def test_signing_in_is_required(client: AsyncClient):
    assert (await client.post(URL)).status_code == 401
