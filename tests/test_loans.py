"""Quotes, loan requests, the automatic credit decision, offers, withdrawal and drafts.

The request → assessment → decision chain crosses from the customer domain to the in-process
banker credit engine and back over the event dispatcher, so these tests publish then drain the
dispatcher to let the handlers run. Business date is 2026-11-15.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlmodel import select

from lendflow.core import db
from lendflow.core.events import dispatch_pending
from lendflow.events import register_all
from lendflow.models.customer import Customer

PASSWORD = "Password1"
CODE = "123456"
PURPOSE = "Business"


async def _drain() -> None:
    """Deliver every pending event, including those handlers publish in turn."""
    while await dispatch_pending():
        pass


async def _auth(client: AsyncClient, phone: str) -> dict[str, str]:
    reg = await client.post(
        "/api/auth/register",
        json={"phone": phone, "email": "a@b.com", "password": PASSWORD, "acceptTerms": True},
    )
    await client.post(
        "/api/auth/otp/verify", json={"challengeId": reg.json()["challengeId"], "code": CODE}
    )
    token = await client.post("/api/auth/token", json={"phone": phone, "password": PASSWORD})
    return {"Authorization": f"Bearer {token.json()['accessToken']}"}


async def _verified(
    client: AsyncClient,
    phone: str,
    *,
    persona: str | None = "an",
    income: int = 20_000_000,
    debt: int = 0,
    employment: str = "SALARIED",
) -> dict[str, str]:
    """A signed-in, VERIFIED customer with a profile — the Phase 5 KYC step, done directly here."""
    register_all()
    headers = await _auth(client, phone)
    async with db.new_session() as session:
        customer = (await session.exec(select(Customer).where(Customer.phone == phone))).one()
        customer.status = "VERIFIED"
        customer.persona = persona
        customer.profile = {
            "employmentType": employment,
            "occupation": "Engineer",
            "employerName": "ACME",
            "monthlyIncome": income,
            "existingMonthlyDebt": debt,
            "currentAddressSameAsId": True,
            "currentAddress": "",
        }
        session.add(customer)
        await session.commit()
    return headers


async def _request_loan(client: AsyncClient, headers: dict, amount: int, term: int = 12) -> dict:
    response = await client.post(
        "/api/loans",
        json={"product": "PL", "amount": amount, "termMonths": term, "purpose": PURPOSE},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.asyncio
async def test_quote(client: AsyncClient):
    headers = await _verified(client, "0900001001")
    response = await client.post(
        "/api/loans/quote",
        json={"product": "PL", "amount": 40_000_000, "termMonths": 12},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["rate"] == 14.0  # persona an -> score 760 -> grade A
    assert body["indicativeGrade"] == "A"
    assert body["emi"] > 0
    assert body["fee"] >= 200_000


@pytest.mark.asyncio
async def test_quote_amount_out_of_range(client: AsyncClient):
    headers = await _verified(client, "0900001002")
    response = await client.post(
        "/api/loans/quote",
        json={"product": "PL", "amount": 1_000_000, "termMonths": 12},
        headers=headers,
    )
    assert response.status_code == 422
    assert "amount" in response.json()["error"]["fields"]


@pytest.mark.asyncio
async def test_small_good_loan_is_auto_approved(client: AsyncClient):
    headers = await _verified(client, "0900001003")
    created = await _request_loan(client, headers, 40_000_000)
    assert created["status"] == "SUBMITTED"
    assert created["syncing"] is True

    await _drain()

    detail = await client.get(f"/api/loans/{created['id']}", headers=headers)
    body = detail.json()
    assert body["status"] == "APPROVED"
    assert body["assessment"]["grade"] == "A"
    assert body["assessment"]["outcome"] == "AUTO_APPROVED"
    assert body["decision"]["amount"] == 40_000_000
    assert body["decision"]["fee"] >= 200_000

    me = await client.get("/api/me", headers=headers)
    assert me.json()["unreadNotifications"] >= 1
    notifs = await client.get("/api/notifications", headers=headers)
    assert any(n["title"] == "Loan approved" for n in notifs.json())


@pytest.mark.asyncio
async def test_large_amount_goes_to_manual_review(client: AsyncClient):
    headers = await _verified(client, "0900001004")
    created = await _request_loan(client, headers, 100_000_000)
    await _drain()
    body = (await client.get(f"/api/loans/{created['id']}", headers=headers)).json()
    assert body["status"] == "MANUAL_REVIEW"
    assert body["assessment"]["outcome"] == "MANUAL_REVIEW"
    assert "AMOUNT_OVER_50M" in body["assessment"]["reasonCodes"]


@pytest.mark.asyncio
async def test_high_dti_is_auto_rejected(client: AsyncClient):
    headers = await _verified(client, "0900001005", debt=15_000_000)
    created = await _request_loan(client, headers, 40_000_000, term=6)
    await _drain()
    body = (await client.get(f"/api/loans/{created['id']}", headers=headers)).json()
    assert body["status"] == "REJECTED"
    assert body["decision"]["reasonCode"] == "DTI_TOO_HIGH"
    assert "more than 50%" in body["decision"]["message"]


@pytest.mark.asyncio
async def test_not_verified_cannot_apply(client: AsyncClient):
    # Only PHONE_VERIFIED, never VERIFIED.
    headers = await _auth(client, "0900001006")
    register_all()
    response = await client.post(
        "/api/loans",
        json={"product": "PL", "amount": 40_000_000, "termMonths": 12, "purpose": PURPOSE},
        headers=headers,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NOT_VERIFIED"


@pytest.mark.asyncio
async def test_one_application_in_progress(client: AsyncClient):
    headers = await _verified(client, "0900001007")
    await _request_loan(client, headers, 100_000_000)  # stays SUBMITTED until assessed
    second = await client.post(
        "/api/loans",
        json={"product": "PL", "amount": 40_000_000, "termMonths": 12, "purpose": PURPOSE},
        headers=headers,
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "APPLICATION_IN_PROGRESS"


@pytest.mark.asyncio
async def test_withdraw_in_manual_review(client: AsyncClient):
    headers = await _verified(client, "0900001008")
    created = await _request_loan(client, headers, 100_000_000)
    await _drain()
    withdrawn = await client.post(f"/api/loans/{created['id']}/withdraw", headers=headers)
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["status"] == "WITHDRAWN"


@pytest.mark.asyncio
async def test_loan_drafts_round_trip(client: AsyncClient):
    headers = await _verified(client, "0900001009")
    saved = await client.put(
        "/api/loans/drafts/PL",
        json={"amount": 30_000_000, "termMonths": 24, "purpose": None, "step": "amount"},
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["amount"] == 30_000_000
    assert saved.json()["step"] == "amount"

    listed = await client.get("/api/loans/drafts", headers=headers)
    assert len(listed.json()) == 1

    one = await client.get("/api/loans/drafts/PL", headers=headers)
    assert one.json()["termMonths"] == 24

    discarded = await client.delete("/api/loans/drafts/PL", headers=headers)
    assert discarded.status_code == 204
    assert (await client.get("/api/loans/drafts/PL", headers=headers)).json() is None


@pytest.mark.asyncio
async def test_sending_loan_discards_its_draft(client: AsyncClient):
    headers = await _verified(client, "0900001010")
    await client.put(
        "/api/loans/drafts/PL",
        json={"amount": 40_000_000, "termMonths": 12, "purpose": PURPOSE, "step": "review"},
        headers=headers,
    )
    await _request_loan(client, headers, 40_000_000)
    assert (await client.get("/api/loans/drafts/PL", headers=headers)).json() is None
