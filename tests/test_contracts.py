"""Contracts, signing, maker-checker disbursement, payments, settlement and end-of-day.

Builds on the Phase 3 auto-approval: an approved unsecured loan becomes a contract, which the
customer signs, operations disburse under maker-checker control, and the customer then repays.
Business date starts at 2026-11-15.
"""

from __future__ import annotations

from datetime import date

import pytest
from httpx import AsyncClient
from sqlmodel import select

from lendflow.core import businessdate, db
from lendflow.core.events import dispatch_pending
from lendflow.core.security import Roles, create_access_token
from lendflow.domains.loan import eod
from lendflow.events import register_all
from lendflow.models.customer import Customer

PASSWORD = "Password1"
CODE = "123456"


def _ops(subject: str, *roles: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(subject, list(roles))}"}


MAKER = _ops("ops-maker", Roles.OPS_MAKER)
CHECKER = _ops("ops-checker", Roles.OPS_CHECKER)
# One person holding both roles, to exercise the maker-cannot-check guard.
BOTH = _ops("ops-both", Roles.OPS_MAKER, Roles.OPS_CHECKER)


async def _drain() -> None:
    while await dispatch_pending():
        pass


async def _verified(client: AsyncClient, phone: str) -> dict[str, str]:
    register_all()
    reg = await client.post(
        "/api/auth/register",
        json={"phone": phone, "email": "a@b.com", "password": PASSWORD, "acceptTerms": True},
    )
    await client.post(
        "/api/auth/otp/verify", json={"challengeId": reg.json()["challengeId"], "code": CODE}
    )
    token = await client.post("/api/auth/token", json={"phone": phone, "password": PASSWORD})
    headers = {"Authorization": f"Bearer {token.json()['accessToken']}"}
    async with db.new_session() as session:
        customer = (await session.exec(select(Customer).where(Customer.phone == phone))).one()
        customer.status = "VERIFIED"
        customer.persona = "an"
        customer.id_card = {
            "ocr": {
                "fullName": "NGUYEN VAN AN",
                "idNumber": "079090001234",
                "dateOfBirth": "1990-05-12",
                "gender": "MALE",
                "expiryDate": "2035-05-12",
                "address": "12 Le Loi, District 1, Ho Chi Minh City",
            },
            "manualData": False,
            "confirmed": True,
        }
        customer.profile = {
            "employmentType": "SALARIED",
            "occupation": "Engineer",
            "employerName": "ACME",
            "monthlyIncome": 20_000_000,
            "existingMonthlyDebt": 0,
            "currentAddressSameAsId": True,
            "currentAddress": "",
        }
        session.add(customer)
        await session.commit()
    return headers


async def _approved_contract(client: AsyncClient, phone: str) -> tuple[dict[str, str], str]:
    """A signed-in customer with one auto-approved loan; returns (headers, contractNo)."""
    headers = await _verified(client, phone)
    created = await client.post(
        "/api/loans",
        json={"product": "PL", "amount": 40_000_000, "termMonths": 12, "purpose": "Business"},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    await _drain()
    contracts = (await client.get("/api/contracts", headers=headers)).json()
    assert len(contracts) == 1
    return headers, contracts[0]["contractNo"]


async def _sign(client: AsyncClient, headers: dict, contract_no: str):
    otp = await client.post(f"/api/contracts/{contract_no}/sign/otp", headers=headers)
    assert otp.status_code == 200, otp.text
    return await client.post(
        f"/api/contracts/{contract_no}/sign",
        json={"challengeId": otp.json()["challengeId"], "code": CODE, "agree": True},
        headers=headers,
    )


async def _disburse(client: AsyncClient, contract_no: str) -> None:
    order = await client.post(
        f"/api/contracts/{contract_no}/disbursements", json={"note": "ok"}, headers=MAKER
    )
    assert order.status_code == 200, order.text
    approved = await client.post(
        f"/api/disbursements/{order.json()['id']}/approve", headers=CHECKER
    )
    assert approved.status_code == 200, approved.text


@pytest.mark.asyncio
async def test_contract_created_on_approval(client: AsyncClient):
    headers, contract_no = await _approved_contract(client, "0900002001")
    body = (await client.get(f"/api/contracts/{contract_no}", headers=headers)).json()
    assert body["status"] == "PENDING_SIGNATURE"
    assert len(body["schedule"]) == 12
    assert body["netAmount"] == body["principal"] - body["fee"]


@pytest.mark.asyncio
async def test_sign_requires_agreement(client: AsyncClient):
    headers, contract_no = await _approved_contract(client, "0900002002")
    otp = await client.post(f"/api/contracts/{contract_no}/sign/otp", headers=headers)
    response = await client.post(
        f"/api/contracts/{contract_no}/sign",
        json={"challengeId": otp.json()["challengeId"], "code": CODE, "agree": False},
        headers=headers,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION"


@pytest.mark.asyncio
async def test_full_journey_to_active(client: AsyncClient):
    headers, contract_no = await _approved_contract(client, "0900002003")
    signed = await _sign(client, headers, contract_no)
    assert signed.status_code == 200, signed.text
    assert signed.json()["status"] == "SIGNED"

    await _disburse(client, contract_no)

    body = (await client.get(f"/api/contracts/{contract_no}", headers=headers)).json()
    assert body["status"] == "ACTIVE"
    assert body["disbursedAt"] is not None
    assert body["firstDueDate"] is not None


@pytest.mark.asyncio
async def test_checker_cannot_be_maker(client: AsyncClient):
    headers, contract_no = await _approved_contract(client, "0900002004")
    await _sign(client, headers, contract_no)
    order = await client.post(
        f"/api/contracts/{contract_no}/disbursements", json={"note": "ok"}, headers=BOTH
    )
    same = await client.post(f"/api/disbursements/{order.json()['id']}/approve", headers=BOTH)
    assert same.status_code == 409
    assert same.json()["error"]["code"] == "MAKER_CHECKER_SAME"


@pytest.mark.asyncio
async def test_pay_instalment(client: AsyncClient):
    headers, contract_no = await _approved_contract(client, "0900002005")
    await _sign(client, headers, contract_no)
    await _disburse(client, contract_no)

    before = (await client.get(f"/api/contracts/{contract_no}", headers=headers)).json()
    emi = before["emi"]
    paid = await client.post(
        "/api/payments",
        json={"contractNo": contract_no, "type": "INSTALLMENT", "amount": emi},
        headers=headers,
    )
    assert paid.status_code == 200, paid.text
    assert paid.json()["status"] == "COMPLETED"
    assert paid.json()["allocation"]["principal"] > 0

    after = (await client.get(f"/api/contracts/{contract_no}", headers=headers)).json()
    assert after["outstandingPrincipal"] < before["outstandingPrincipal"]
    assert len(after["payments"]) == 1


@pytest.mark.asyncio
async def test_payment_not_allowed_before_active(client: AsyncClient):
    headers, contract_no = await _approved_contract(client, "0900002006")
    # Still PENDING_SIGNATURE.
    response = await client.post(
        "/api/payments",
        json={"contractNo": contract_no, "type": "INSTALLMENT", "amount": 1_000_000},
        headers=headers,
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PAYMENT_NOT_ALLOWED"


@pytest.mark.asyncio
async def test_settlement_quote_and_ops_settle(client: AsyncClient):
    headers, contract_no = await _approved_contract(client, "0900002007")
    await _sign(client, headers, contract_no)
    await _disburse(client, contract_no)

    quote = await client.get(f"/api/contracts/{contract_no}/settlement-quote", headers=headers)
    assert quote.status_code == 200, quote.text
    assert quote.json()["total"] > 0

    settled = await client.post(f"/api/contracts/{contract_no}/settle", headers=CHECKER)
    assert settled.status_code == 200, settled.text
    body = (await client.get(f"/api/contracts/{contract_no}", headers=headers)).json()
    assert body["status"] == "SETTLED"


@pytest.mark.asyncio
async def test_eod_marks_overdue_and_accrues_penalty(client: AsyncClient):
    headers, contract_no = await _approved_contract(client, "0900002008")
    await _sign(client, headers, contract_no)
    await _disburse(client, contract_no)

    # Move the business date past the first instalment and run end-of-day.
    async with db.new_session() as session:
        await businessdate.apply(session, date(2026, 12, 20))
    async with db.new_session() as session:
        await eod.run(session)

    body = (await client.get(f"/api/contracts/{contract_no}", headers=headers)).json()
    assert body["status"] == "OVERDUE"
    assert body["dpd"] > 0
    assert body["penaltyAccrued"] > 0

    runs = await client.get("/api/eod-runs", headers=MAKER)
    assert runs.status_code == 200
    assert runs.json()[0]["contractsProcessed"] >= 1


@pytest.mark.asyncio
async def test_eod_expires_unsigned_contract(client: AsyncClient):
    headers, contract_no = await _approved_contract(client, "0900002009")
    # Never signed; move past the 7-day signing window.
    async with db.new_session() as session:
        await businessdate.apply(session, date(2026, 11, 30))
    async with db.new_session() as session:
        await eod.run(session)
    body = (await client.get(f"/api/contracts/{contract_no}", headers=headers)).json()
    assert body["status"] == "EXPIRED"


@pytest.mark.asyncio
async def test_ops_sees_contract_summary(client: AsyncClient):
    headers, contract_no = await _approved_contract(client, "0900002010")
    await _sign(client, headers, contract_no)
    listed = await client.get("/api/contracts", headers=MAKER)
    assert listed.status_code == 200, listed.text
    summary = next(c for c in listed.json() if c["contractNo"] == contract_no)
    assert summary["status"] == "SIGNED"
    assert summary["borrowerName"] == "NGUYEN VAN AN"
