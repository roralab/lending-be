"""Deleting your own account, which is possible until the identity check starts."""

from __future__ import annotations

import io

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlmodel import select

from lendflow.core.db import new_session
from lendflow.models.customer import Customer
from lendflow.models.loan_draft import LoanDraft
from lendflow.models.otp import OtpChallenge

PHONE = "0900006001"
OTHER = "0900006002"
PASSWORD = "Password1"
CODE = "123456"


async def _registered(client: AsyncClient, phone: str = PHONE, *, verify: bool = True) -> dict:
    created = await client.post(
        "/api/auth/register",
        json={"phone": phone, "email": "a@b.com", "password": PASSWORD, "acceptTerms": True},
    )
    assert created.status_code == 201, created.text
    if verify:
        body = {"challengeId": created.json()["challengeId"], "code": CODE}
        assert (await client.post("/api/auth/otp/verify", json=body)).status_code == 200
    token = await client.post("/api/auth/token", json={"phone": phone, "password": PASSWORD})
    return {"Authorization": f"Bearer {token.json()['accessToken']}"}


async def _rows(model) -> list:
    async with new_session() as session:
        return list((await session.exec(select(model))).all())


@pytest.mark.asyncio
@pytest.mark.parametrize("verify", [True, False])
async def test_deleting_removes_the_customer_and_nobody_else(client: AsyncClient, verify: bool):
    headers = await _registered(client, verify=verify)
    other = await _registered(client, OTHER)
    for who in (headers, other):
        draft = await client.put("/api/loans/drafts/PL", json={"amount": 20_000_000}, headers=who)
        assert draft.status_code == 200, draft.text

    assert (await client.delete("/api/me", headers=headers)).status_code == 204

    assert [c.phone for c in await _rows(Customer)] == [OTHER]
    assert [o.phone for o in await _rows(OtpChallenge)] == [OTHER]
    assert len(await _rows(LoanDraft)) == 1
    signed_in = await client.post("/api/auth/token", json={"phone": PHONE, "password": PASSWORD})
    assert signed_in.status_code == 401
    assert (await client.get("/api/me", headers=other)).status_code == 200


@pytest.mark.asyncio
async def test_an_old_token_does_not_open_the_next_account_on_that_number(client: AsyncClient):
    old = await _registered(client)
    assert (await client.delete("/api/me", headers=old)).status_code == 204
    new = await _registered(client)

    assert (await client.get("/api/me", headers=old)).status_code == 401
    assert (await client.delete("/api/me", headers=old)).status_code == 401
    assert (await client.get("/api/me", headers=new)).status_code == 200


@pytest.mark.asyncio
async def test_the_account_stays_once_the_identity_check_has_started(client: AsyncClient):
    headers = await _registered(client)
    image = io.BytesIO()
    Image.new("RGB", (800, 500), (90, 120, 150)).save(image, format="PNG")
    # A photo that cannot be read: the status does not change, but the attempt counts.
    files = {
        side: (f"random-{side}.png", image.getvalue(), "image/png") for side in ("front", "back")
    }
    await client.post("/api/ekyc/id-card", files=files, headers=headers)

    refused = await client.delete("/api/me", headers=headers)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "INVALID_TRANSITION"
    assert (await client.get("/api/me", headers=headers)).status_code == 200


@pytest.mark.asyncio
async def test_signing_in_is_required(client: AsyncClient):
    assert (await client.delete("/api/me")).status_code == 401
