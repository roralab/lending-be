"""Rules that depend on the calendar, on limits and on what a banker types.

The daily clock, running-loan limit, offers, paying a loan off, notes, reminders and saved forms.
Business date starts at 2026-11-15.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from httpx import AsyncClient
from sqlmodel import select

from lendflow import daily
from lendflow.core import businessdate, db
from lendflow.domains.loan import eod
from lendflow.models.disbursement import EodRun
from tests.test_banker import _decide, _in_review, _staff
from tests.test_contracts import (
    CHECKER,
    MAKER,
    _approved_contract,
    _disburse,
    _drain,
    _sign,
    _verified,
)

START = date(2026, 11, 15)


async def _apply(client: AsyncClient, headers: dict, **changes):
    body = {"product": "PL", "amount": 40_000_000, "termMonths": 12, "purpose": "Business"}
    return await client.post("/api/loans", json={**body, **changes}, headers=headers)


async def _move_to(day: date) -> int:
    moved = await daily.move_to(day)
    await _drain()
    return moved


async def _running_loan(client: AsyncClient, phone: str) -> tuple[dict[str, str], str]:
    headers, contract_no = await _approved_contract(client, phone)
    await _sign(client, headers, contract_no)
    await _disburse(client, contract_no)
    await _drain()
    return headers, contract_no


async def _contract(client: AsyncClient, headers: dict, contract_no: str) -> dict:
    return (await client.get(f"/api/contracts/{contract_no}", headers=headers)).json()


async def _pay(client: AsyncClient, headers: dict, contract_no: str, amount: int):
    return await client.post(
        "/api/payments",
        json={"contractNo": contract_no, "type": "INSTALLMENT", "amount": amount},
        headers=headers,
    )


async def _titles(client: AsyncClient, headers: dict) -> list[str]:
    return [n["title"] for n in (await client.get("/api/notifications", headers=headers)).json()]


# ---------------- the daily clock ----------------


@pytest.mark.asyncio
async def test_every_missed_day_gets_its_own_end_of_day(client: AsyncClient):
    assert await _move_to(START + timedelta(days=3)) == 3
    assert businessdate.today() == START + timedelta(days=3)
    # Nothing happens twice on the same date, and the date never goes back.
    assert await _move_to(START + timedelta(days=3)) == 0
    assert await _move_to(START) == 0
    assert businessdate.today() == START + timedelta(days=3)

    runs = (await client.get("/api/eod-runs", headers=MAKER)).json()
    assert [r["businessDate"] for r in runs] == ["2026-11-18", "2026-11-17", "2026-11-16"]
    assert {r["status"] for r in runs} == {"COMPLETED"}


@pytest.mark.asyncio
async def test_a_day_that_fails_is_not_skipped(client: AsyncClient, monkeypatch):
    real = eod.process

    async def broken(session, today):
        await real(session, today)
        raise RuntimeError("boom")

    monkeypatch.setattr(eod, "process", broken)
    with pytest.raises(RuntimeError):
        await daily.move_to(START + timedelta(days=1))
    assert businessdate.today() == START
    async with db.new_session() as session:
        assert (await session.exec(select(EodRun))).all() == []

    monkeypatch.setattr(eod, "process", real)
    assert await _move_to(START + timedelta(days=1)) == 1


@pytest.mark.asyncio
async def test_catching_up_charges_late_interest_for_each_day(client: AsyncClient):
    headers, contract_no = await _running_loan(client, "0900005001")
    await _move_to(date(2026, 12, 15))
    assert (await _contract(client, headers, contract_no))["status"] == "ACTIVE"

    await _move_to(date(2026, 12, 25))
    late = await _contract(client, headers, contract_no)
    assert (late["status"], late["dpd"], late["debtGroup"]) == ("OVERDUE", 10, 2)
    assert late["penaltyAccrued"] == 17_980  # 1,798 a day for ten days


@pytest.mark.asyncio
async def test_contract_cannot_be_signed_after_its_deadline(client: AsyncClient):
    headers, contract_no = await _approved_contract(client, "0900005002")
    async with db.new_session() as session:  # the date moved and the end of day has not run yet
        await businessdate.apply(session, date(2026, 11, 23))
    refused = await client.post(f"/api/contracts/{contract_no}/sign/otp", headers=headers)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "CONTRACT_EXPIRED"


@pytest.mark.asyncio
async def test_customer_is_reminded_once_three_days_before(client: AsyncClient):
    headers, _ = await _running_loan(client, "0900005003")
    await _move_to(date(2026, 12, 11))
    assert "Payment due soon" not in await _titles(client, headers)
    await _move_to(date(2026, 12, 16))
    inbox = (await client.get("/api/notifications", headers=headers)).json()
    reminders = [n for n in inbox if n["title"] == "Payment due soon"]
    assert len(reminders) == 1
    assert "3,592,000" in reminders[0]["body"]


# ---------------- at most two running loans (R-PRD-7) ----------------


@pytest.mark.asyncio
async def test_third_running_loan_is_refused(client: AsyncClient):
    headers = await _verified(client, "0900005010")
    assert (await _apply(client, headers)).status_code == 200
    await _drain()
    assert (await _apply(client, headers)).status_code == 200
    # Refused already while the contract of the second one is still being drawn up.
    for _ in range(2):
        third = await _apply(client, headers)
        assert third.status_code == 409
        await _drain()
    assert third.json()["error"]["code"] == "ACTIVE_LOAN_LIMIT"

    # A contract nobody signed expires and makes room again.
    await _move_to(START + timedelta(days=8))
    assert (await _apply(client, headers)).status_code == 200


# ---------------- paying everything off ----------------


@pytest.mark.asyncio
async def test_paying_the_total_to_clear_today_closes_the_loan(client: AsyncClient):
    headers, contract_no = await _running_loan(client, "0900005020")
    total = (await _contract(client, headers, contract_no))["totalOutstanding"]
    assert total == 40_466_667

    assert (await _pay(client, headers, contract_no, total + 1)).status_code == 422
    paid = await _pay(client, headers, contract_no, total)
    assert paid.status_code == 200, paid.text
    assert paid.json()["allocation"] == {
        "penalty": 0,
        "overdueInterest": 0,
        "overduePrincipal": 0,
        "interest": 466_667,
        "principal": 40_000_000,
    }
    closed = await _contract(client, headers, contract_no)
    assert (closed["status"], closed["totalOutstanding"]) == ("CLOSED", 0)
    assert {row["status"] for row in closed["schedule"]} == {"PAID"}


@pytest.mark.asyncio
async def test_one_dong_less_leaves_the_loan_running(client: AsyncClient):
    headers, contract_no = await _running_loan(client, "0900005021")
    total = (await _contract(client, headers, contract_no))["totalOutstanding"]
    assert (await _pay(client, headers, contract_no, total - 1)).status_code == 200
    assert (await _contract(client, headers, contract_no))["status"] == "ACTIVE"


@pytest.mark.asyncio
async def test_overdue_loan_can_be_paid_off(client: AsyncClient):
    headers, contract_no = await _running_loan(client, "0900005022")
    await _move_to(date(2026, 12, 25))
    late = await _contract(client, headers, contract_no)
    assert (await _pay(client, headers, contract_no, late["totalOutstanding"])).status_code == 200
    closed = await _contract(client, headers, contract_no)
    assert (closed["status"], closed["dpd"], closed["overdueAmount"]) == ("CLOSED", 0, 0)


# ---------------- offers (R-AUT-7, R-AUT-8) ----------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("amount", "term", "field"),
    [
        (1, 999, "amount"),
        (9_000_000, 60, "amount"),  # below the product's smallest loan
        (80_500_000, 60, "amount"),  # not a whole step
        (80_000_000, 61, "termMonths"),  # longer than the product's longest term
        (80_000_000, 0, "termMonths"),
        (100_000_000, 60, "amount"),  # changes nothing
    ],
)
async def test_offer_stays_inside_the_product(
    client: AsyncClient, amount: int, term: int, field: str
):
    application_id = await _in_review(client, "0900005030")
    officer = await _staff(client, "credit.officer1")
    refused = await _decide(
        client, application_id, officer, decision="COUNTER_OFFERED", amount=amount, termMonths=term
    )
    assert refused.status_code == 422, refused.text
    assert field in refused.json()["error"]["fields"]


async def _offered(client: AsyncClient, phone: str) -> tuple[dict[str, str], str]:
    headers = await _verified(client, phone)
    application_id = (await _apply(client, headers, amount=100_000_000, termMonths=24)).json()["id"]
    await _drain()
    officer = await _staff(client, "credit.officer1")
    offer = await _decide(
        client,
        application_id,
        officer,
        decision="COUNTER_OFFERED",
        amount=10_000_000,
        termMonths=60,
        note="Lower income than stated",
    )
    assert offer.status_code == 200, offer.text
    await _drain()
    return headers, application_id


@pytest.mark.asyncio
async def test_unanswered_offer_cancels_the_application(client: AsyncClient):
    headers, application_id = await _offered(client, "0900005031")
    await _move_to(START + timedelta(days=7))
    loan = await client.get(f"/api/loans/{application_id}", headers=headers)
    assert loan.json()["status"] == "COUNTER_OFFERED"  # the last day still counts

    await _move_to(START + timedelta(days=8))
    loan = await client.get(f"/api/loans/{application_id}", headers=headers)
    assert loan.json()["status"] == "CANCELLED"
    assert "Offer expired" in await _titles(client, headers)
    assert (await _apply(client, headers)).status_code == 200


@pytest.mark.asyncio
async def test_answer_on_the_last_day_wins_over_the_expiry(client: AsyncClient):
    headers, application_id = await _offered(client, "0900005032")
    await _move_to(START + timedelta(days=7))
    accepted = await client.post(
        f"/api/loans/{application_id}/offer-response", json={"accept": True}, headers=headers
    )
    assert accepted.status_code == 200, accepted.text
    await _move_to(START + timedelta(days=8))  # midnight passes before the answer is handled
    loan = await client.get(f"/api/loans/{application_id}", headers=headers)
    assert loan.json()["status"] == "APPROVED"


# ---------------- notes, history and the customer file ----------------


@pytest.mark.asyncio
async def test_notes_are_kept_in_the_history(client: AsyncClient):
    application_id = await _in_review(client, "0900005040", amount=400_000_000)
    officer = await _staff(client, "credit.officer1")
    await client.post(
        f"/api/applications/{application_id}/escalate",
        json={"note": "Above my limit"},
        headers=officer,
    )
    manager = await _staff(client, "credit.manager1")
    approved = await _decide(
        client, application_id, manager, decision="APPROVED", note="Long-standing customer"
    )
    detail = approved.json()
    assert detail["decision"]["note"] == "Long-standing customer"
    trail = [(row["action"], row["actor"], row["reason"]) for row in detail["auditTrail"]]
    assert ("ESCALATED", "credit.officer1", "Above my limit") in trail
    assert ("APPROVED", "credit.manager1", "Long-standing customer") in trail


@pytest.mark.asyncio
async def test_override_note_is_kept(client: AsyncClient):
    headers = await _verified(client, "0900005041")
    created = await _apply(client, headers, amount=500_000_000, termMonths=12)  # DTI above 50%
    await _drain()
    manager = await _staff(client, "credit.manager1")
    path = f"/api/applications/{created.json()['id']}"
    overridden = await client.post(
        f"{path}/override", json={"note": "Income confirmed by phone"}, headers=manager
    )
    assert overridden.status_code == 200, overridden.text
    last = overridden.json()["auditTrail"][-1]
    assert (last["action"], last["reason"]) == ("OVERRIDDEN", "Income confirmed by phone")


@pytest.mark.asyncio
async def test_note_on_a_payment_is_kept(client: AsyncClient):
    _, contract_no = await _running_loan(client, "0900005042")
    path = f"/api/contracts/{contract_no}"
    body = {"type": "INSTALLMENT", "amount": 1_000_000}
    recorded = await client.post(
        f"{path}/payments", json={**body, "note": "Cash at the counter"}, headers=MAKER
    )
    assert recorded.json()["note"] == "Cash at the counter"
    await client.post(f"{path}/payments", json=body, headers=MAKER)
    detail = (await client.get(path, headers=CHECKER)).json()
    assert [p["note"] for p in detail["payments"]] == ["Cash at the counter", None]


@pytest.mark.asyncio
async def test_customer_file_shows_the_overdue_loan(client: AsyncClient):
    headers, contract_no = await _running_loan(client, "0900005043")
    officer = await _staff(client, "credit.officer1")
    application = (await client.get("/api/applications?queue=all", headers=officer)).json()[0]
    path = f"/api/customers/{application['customerId']}/360"
    clean = (await client.get(path, headers=officer)).json()["creditProfile"]
    assert (clean["hasOverdue"], clean["activeContracts"]) == (False, 1)
    assert (clean["outstandingTotal"], clean["monthlyCommitment"]) == (40_000_000, 3_592_000)

    await _move_to(date(2026, 12, 25))
    late = (await client.get(path, headers=officer)).json()
    assert late["creditProfile"]["hasOverdue"] is True
    assert late["ocr"]["fullName"] == "NGUYEN VAN AN"
    assert [a["id"] for a in late["applications"]] == [application["id"]]
    assert "APPROVED" in [row["action"] for row in late["auditTrail"]]

    # Paid off late: it is over, but it does not count as settled on time.
    total = (await _contract(client, headers, contract_no))["totalOutstanding"]
    await _pay(client, headers, contract_no, total)
    after = (await client.get(path, headers=officer)).json()["creditProfile"]
    assert (after["hasOverdue"], after["maxDpd"], after["settledOnTime"]) == (False, 10, 0)


@pytest.mark.asyncio
async def test_customer_file_is_for_bankers_only(client: AsyncClient):
    headers = await _verified(client, "0900005044")
    assert (await client.get("/api/customers/CUS-000001/360", headers=headers)).status_code == 403
    officer = await _staff(client, "kyc.officer1")
    missing = await client.get("/api/customers/CUS-999999/360", headers=officer)
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_late_badge_after_two_working_days(client: AsyncClient):
    await _in_review(client, "0900005045")  # Sunday 15 November: due on Tuesday the 17th
    officer = await _staff(client, "credit.officer1")
    for day, late in ((17, False), (18, True)):
        await _move_to(date(2026, 11, day))
        row = (await client.get("/api/applications?queue=review", headers=officer)).json()[0]
        assert row["slaBreached"] is late


# ---------------- a saved secured loan ----------------


async def _upload(client: AsyncClient, headers: dict, doc_type: str, content: bytes):
    return await client.post(
        "/api/documents",
        data={"type": doc_type},
        files={"file": ("land.pdf", b"%PDF-1.4 " + content, "application/pdf")},
        headers=headers,
    )


async def _saved_secured_form(client: AsyncClient, phone: str) -> tuple[dict[str, str], str]:
    headers = await _verified(client, phone)
    uploaded = await _upload(client, headers, "LAND_USE_CERTIFICATE", b"deed")
    document_id = uploaded.json()["id"]
    saved = await client.put(
        "/api/loans/drafts/SL",
        json={
            "amount": 700_000_000,
            "collateral": {"type": "PROPERTY", "documentIds": [document_id]},
        },
        headers=headers,
    )
    assert saved.status_code == 200, saved.text
    return headers, document_id


@pytest.mark.asyncio
async def test_saved_secured_loan_brings_its_files_back(client: AsyncClient):
    headers, document_id = await _saved_secured_form(client, "0900005050")
    draft = (await client.get("/api/loans/drafts/SL", headers=headers)).json()
    files = draft["collateral"]["documents"]
    assert [(f["id"], f["type"], f["fileName"]) for f in files] == [
        (document_id, "LAND_USE_CERTIFICATE", "land.pdf")
    ]


@pytest.mark.asyncio
async def test_starting_over_forgets_the_files(client: AsyncClient):
    headers, _ = await _saved_secured_form(client, "0900005051")
    assert (await _upload(client, headers, "LAND_USE_CERTIFICATE", b"deed")).status_code == 409
    await client.delete("/api/loans/drafts/SL", headers=headers)
    assert (await _upload(client, headers, "LAND_USE_CERTIFICATE", b"deed")).status_code == 201


@pytest.mark.asyncio
async def test_saved_form_is_kept_for_thirty_days(client: AsyncClient):
    headers, _ = await _saved_secured_form(client, "0900005052")
    await _move_to(START + timedelta(days=30))
    assert len((await client.get("/api/loans/drafts", headers=headers)).json()) == 1
    await _move_to(START + timedelta(days=31))
    assert (await client.get("/api/loans/drafts", headers=headers)).json() == []
    assert (await _upload(client, headers, "LAND_USE_CERTIFICATE", b"deed")).status_code == 201
