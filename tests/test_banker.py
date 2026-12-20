"""Staff sign-in, the KYC decision loop and manual credit decisions (design 6.4, 6.6, 6.7).

This drives the real onboarding over HTTP (no faked VERIFIED): a customer submits, B's KYC queue
picks the case up from the event, a KYC officer decides, and the customer becomes VERIFIED — after
which the Phase 3/4 loan journey applies. Business date 2026-11-15; OTP_MODE=fixed (code 123456).
"""

from __future__ import annotations

import io

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlmodel import select

from lendflow.core.db import new_session
from lendflow.core.events import dispatch_pending
from lendflow.events import register_all
from lendflow.models.banker_application import BankerApplication
from lendflow.models.contract import Contract

PASSWORD = "Password1"
CODE = "123456"
STAFF_PASSWORD = "Lendflow1"


def _img() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (800, 500), (90, 120, 150)).save(buf, format="PNG")
    return buf.getvalue()


_PDF = b"%PDF-1.4\n% a tiny pdf for the sniffer\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


async def _drain() -> None:
    while await dispatch_pending():
        pass


async def _staff(
    client: AsyncClient, username: str, password: str = STAFF_PASSWORD
) -> dict[str, str]:
    response = await client.post("/api/staff/token", json={"phone": username, "password": password})
    response.raise_for_status()
    return {"Authorization": f"Bearer {response.json()['accessToken']}"}


async def _submit_onboarding(
    client: AsyncClient, phone: str, persona: str = "an"
) -> dict[str, str]:
    """Full onboarding over HTTP up to UNDER_REVIEW; returns the customer's auth header."""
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

    files = {
        "front": (f"{persona}-id-front.png", _img(), "image/png"),
        "back": (f"{persona}-id-back.png", _img(), "image/png"),
    }
    await client.post("/api/ekyc/id-card", files=files, headers=headers)
    await client.post("/api/ekyc/id-card/confirm", json={}, headers=headers)
    await client.post(
        "/api/ekyc/selfie",
        files={"selfie": (f"{persona}-selfie.png", _img(), "image/png")},
        headers=headers,
    )
    await client.put(
        "/api/profile",
        json={
            "employmentType": "OTHER",
            "occupation": "Freelancer",
            "employerName": "",
            "monthlyIncome": 20_000_000,
            "existingMonthlyDebt": 0,
            "currentAddressSameAsId": True,
            "currentAddress": "",
        },
        headers=headers,
    )
    await client.post(
        "/api/documents",
        data={"type": "INCOME_PROOF"},
        files={"file": ("payslip.pdf", _PDF, "application/pdf")},
        headers=headers,
    )
    submit = await client.post("/api/onboarding/submit", headers=headers)
    assert submit.status_code == 200, submit.text
    return headers


async def _one_kyc_case(client: AsyncClient, officer: dict) -> dict:
    queue = await client.get("/api/kyc-cases", headers=officer)
    assert queue.status_code == 200, queue.text
    assert queue.json(), "expected a KYC case in the PENDING queue"
    return queue.json()[0]


@pytest.mark.asyncio
async def test_staff_token_rejects_bad_password(client: AsyncClient):
    register_all()
    bad = await client.post("/api/staff/token", json={"phone": "kyc.officer1", "password": "nope"})
    assert bad.status_code == 401
    good = await client.post(
        "/api/staff/token", json={"phone": "kyc.officer1", "password": STAFF_PASSWORD}
    )
    assert good.status_code == 200
    assert good.json()["tokenType"] == "Bearer"


@pytest.mark.asyncio
async def test_kyc_queue_populated_from_event(client: AsyncClient):
    await _submit_onboarding(client, "0900003001")
    await _drain()
    officer = await _staff(client, "kyc.officer1")
    case = await _one_kyc_case(client, officer)
    assert case["priority"] == "GREEN"  # persona an: clean, auto OCR
    assert case["status"] == "PENDING"
    assert case["fullName"] == "NGUYEN VAN AN"


@pytest.mark.asyncio
async def test_kyc_verified_makes_customer_verified(client: AsyncClient):
    headers = await _submit_onboarding(client, "0900003002")
    await _drain()
    officer = await _staff(client, "kyc.officer1")
    case = await _one_kyc_case(client, officer)

    decided = await client.post(
        f"/api/kyc-cases/{case['id']}/decision", json={"decision": "VERIFIED"}, headers=officer
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["summary"]["status"] == "DECIDED"

    await _drain()
    me = await client.get("/api/me", headers=headers)
    assert me.json()["onboardingStatus"] == "VERIFIED"


@pytest.mark.asyncio
async def test_kyc_info_requested(client: AsyncClient):
    headers = await _submit_onboarding(client, "0900003003")
    await _drain()
    officer = await _staff(client, "kyc.officer1")
    case = await _one_kyc_case(client, officer)

    decided = await client.post(
        f"/api/kyc-cases/{case['id']}/decision",
        json={
            "decision": "INFO_REQUESTED",
            "docTypes": ["INCOME_PROOF"],
            "note": "Please resend a clearer payslip.",
        },
        headers=officer,
    )
    assert decided.status_code == 200, decided.text
    await _drain()
    onboarding = await client.get("/api/onboarding", headers=headers)
    body = onboarding.json()
    assert body["status"] == "INFO_REQUESTED"
    assert body["infoRequest"]["docTypes"] == ["INCOME_PROOF"]


@pytest.mark.asyncio
async def test_blacklist_persona_auto_rejected(client: AsyncClient):
    headers = await _submit_onboarding(client, "0900003004", persona="em")  # AML BLACKLIST
    await _drain()
    me = await client.get("/api/me", headers=headers)
    assert me.json()["onboardingStatus"] == "REJECTED"


async def _verified_customer(client: AsyncClient, phone: str) -> dict[str, str]:
    headers = await _submit_onboarding(client, phone)
    await _drain()
    officer = await _staff(client, "kyc.officer1")
    case = await _one_kyc_case(client, officer)
    await client.post(
        f"/api/kyc-cases/{case['id']}/decision", json={"decision": "VERIFIED"}, headers=officer
    )
    await _drain()
    return headers


@pytest.mark.asyncio
async def test_manual_review_credit_approval_creates_contract(client: AsyncClient):
    headers = await _verified_customer(client, "0900003005")
    # 100M PL: good grade but over the 50M auto-approve ceiling -> manual review.
    created = await client.post(
        "/api/loans",
        json={"product": "PL", "amount": 100_000_000, "termMonths": 24, "purpose": "Business"},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    application_id = created.json()["id"]
    await _drain()

    officer = await _staff(client, "credit.officer1")
    queue = await client.get("/api/applications?queue=review", headers=officer)
    assert any(a["id"] == application_id for a in queue.json())

    decided = await client.post(
        f"/api/applications/{application_id}/decision",
        json={"decision": "APPROVED"},
        headers=officer,
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["summary"]["status"] == "APPROVED"

    await _drain()
    loan = await client.get(f"/api/loans/{application_id}", headers=headers)
    assert loan.json()["status"] == "APPROVED"
    contracts = await client.get("/api/contracts", headers=headers)
    assert len(contracts.json()) == 1


@pytest.mark.asyncio
async def test_credit_decision_over_officer_limit_is_blocked(client: AsyncClient):
    headers = await _verified_customer(client, "0900003006")
    created = await client.post(
        "/api/loans",
        json={"product": "PL", "amount": 400_000_000, "termMonths": 60, "purpose": "Business"},
        headers=headers,
    )
    await _drain()
    officer = await _staff(client, "credit.officer1")  # limit 300M
    blocked = await client.post(
        f"/api/applications/{created.json()['id']}/decision",
        json={"decision": "APPROVED"},
        headers=officer,
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "AUTHORITY_EXCEEDED"


@pytest.mark.asyncio
async def test_credit_manager_can_approve_large_loan(client: AsyncClient):
    headers = await _verified_customer(client, "0900003007")
    created = await client.post(
        "/api/loans",
        json={"product": "PL", "amount": 400_000_000, "termMonths": 60, "purpose": "Business"},
        headers=headers,
    )
    await _drain()
    manager = await _staff(client, "credit.manager1")
    decided = await client.post(
        f"/api/applications/{created.json()['id']}/decision",
        json={"decision": "APPROVED"},
        headers=manager,
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["summary"]["status"] == "APPROVED"


# ---------------- who may decide what (design section 6.7) ----------------


async def _in_review(
    client: AsyncClient, phone: str, amount: int = 100_000_000, term: int = 60
) -> str:
    headers = await _verified_customer(client, phone)
    created = await client.post(
        "/api/loans",
        json={"product": "PL", "amount": amount, "termMonths": term, "purpose": "Business"},
        headers=headers,
    )
    assert created.status_code == 200, created.text
    await _drain()
    return created.json()["id"]


async def _decide(client: AsyncClient, application_id: str, headers: dict, **body):
    return await client.post(
        f"/api/applications/{application_id}/decision", json=body, headers=headers
    )


async def _status(client: AsyncClient, application_id: str, headers: dict) -> str:
    detail = await client.get(f"/api/applications/{application_id}", headers=headers)
    return detail.json()["summary"]["status"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {"decision": "APPROVED", "amount": 1},
        {"decision": "REJECTED", "reasonCode": "BANKER_DECLINED"},
        {"decision": "COUNTER_OFFERED", "amount": 200_000_000, "termMonths": 60},
    ],
)
async def test_officer_may_only_escalate_above_the_limit(client: AsyncClient, body: dict):
    application_id = await _in_review(client, "0900003010", amount=400_000_000)
    officer = await _staff(client, "credit.officer1")

    blocked = await _decide(client, application_id, officer, **body)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "AUTHORITY_EXCEEDED"
    assert await _status(client, application_id, officer) == "MANUAL_REVIEW"

    escalated = await client.post(
        f"/api/applications/{application_id}/escalate", json={"note": "Too big"}, headers=officer
    )
    assert escalated.status_code == 200


@pytest.mark.asyncio
async def test_officer_limit_is_inclusive(client: AsyncClient):
    application_id = await _in_review(client, "0900003011", amount=300_000_000)
    officer = await _staff(client, "credit.officer1")
    assert (await _decide(client, application_id, officer, decision="APPROVED")).status_code == 200


@pytest.mark.asyncio
async def test_only_a_manager_decides_an_escalated_case(client: AsyncClient):
    application_id = await _in_review(client, "0900003012")  # within the officer's own limit
    officer = await _staff(client, "credit.officer1")
    await client.post(
        f"/api/applications/{application_id}/escalate", json={"note": "Please"}, headers=officer
    )

    blocked = await _decide(client, application_id, officer, decision="APPROVED")
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "AUTHORITY_EXCEEDED"

    manager = await _staff(client, "credit.manager1")
    assert (await _decide(client, application_id, manager, decision="APPROVED")).status_code == 200


@pytest.mark.asyncio
async def test_grade_d_is_flagged_for_a_manager(client: AsyncClient):
    application_id = await _in_review(client, "0900003013")
    async with new_session() as session:
        application = await session.get(BankerApplication, application_id)
        assert application is not None
        application.risk_grade = "D"
        session.add(application)
        await session.commit()
    officer = await _staff(client, "credit.officer1")
    detail = await client.get(f"/api/applications/{application_id}", headers=officer)
    assert detail.json()["requiresEscalation"] is True
    blocked = await _decide(client, application_id, officer, decision="APPROVED")
    assert blocked.json()["error"]["code"] == "AUTHORITY_EXCEEDED"


@pytest.mark.asyncio
async def test_kyc_verifier_cannot_decide_the_same_customers_loan(client: AsyncClient):
    admin = await _staff(client, "admin")  # holds both roles
    headers = await _submit_onboarding(client, "0900003014")
    await _drain()
    case = await _one_kyc_case(client, admin)
    await client.post(
        f"/api/kyc-cases/{case['id']}/decision", json={"decision": "VERIFIED"}, headers=admin
    )
    await _drain()

    # Refused by the table on debt-to-income, so the override path is covered as well.
    refused = await client.post(
        "/api/loans",
        json={"product": "PL", "amount": 500_000_000, "termMonths": 6, "purpose": "Business"},
        headers=headers,
    )
    await _drain()
    override = f"/api/applications/{refused.json()['id']}/override"
    note = {"note": "Has other income sources"}
    blocked = await client.post(override, json=note, headers=admin)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "SAME_OFFICER_AS_KYC"

    review = await client.post(
        "/api/loans",
        json={"product": "PL", "amount": 100_000_000, "termMonths": 60, "purpose": "Business"},
        headers=headers,
    )
    await _drain()
    blocked = await _decide(client, review.json()["id"], admin, decision="APPROVED")
    assert blocked.json()["error"]["code"] == "SAME_OFFICER_AS_KYC"

    manager = await _staff(client, "credit.manager1")
    assert (await client.post(override, json=note, headers=manager)).status_code == 200
    decided = await _decide(client, review.json()["id"], manager, decision="APPROVED")
    assert decided.status_code == 200


@pytest.mark.asyncio
async def test_overdue_customer_is_refused_and_nobody_can_override(client: AsyncClient):
    headers = await _verified_customer(client, "0900003015")
    small = {"product": "PL", "amount": 40_000_000, "termMonths": 12, "purpose": "Business"}
    await client.post("/api/loans", json=small, headers=headers)  # approved automatically
    await _drain()
    async with new_session() as session:
        contract = (await session.exec(select(Contract))).one()
        contract.status = "OVERDUE"
        session.add(contract)
        await session.commit()

    again = await client.post("/api/loans", json=small, headers=headers)
    await _drain()
    manager = await _staff(client, "credit.manager1")
    detail = await client.get(f"/api/applications/{again.json()['id']}", headers=manager)
    assert detail.json()["summary"]["status"] == "REJECTED"
    assert detail.json()["summary"]["reasonCodes"] == ["OVERDUE_EXISTING"]

    blocked = await client.post(
        f"/api/applications/{again.json()['id']}/override",
        json={"note": "Promised to pay tomorrow"},
        headers=manager,
    )
    assert blocked.json()["error"]["code"] == "OVERRIDE_NOT_ALLOWED"


@pytest.mark.asyncio
async def test_failed_sign_ins_are_limited_per_account(client: AsyncClient):
    for attempt in range(10):
        bad = await client.post(
            "/api/staff/token",
            json={"phone": "admin", "password": "nope"},
            headers={"X-Forwarded-For": f"10.0.0.{attempt}"},  # must not buy more guesses
        )
        assert bad.status_code == 401
    right = {"phone": "admin", "password": STAFF_PASSWORD}
    blocked = await client.post("/api/staff/token", json=right)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"

    for _ in range(15):  # another account is untouched, and success is never counted
        await _staff(client, "kyc.officer1")


@pytest.mark.asyncio
async def test_failed_customer_sign_ins_are_limited(client: AsyncClient):
    body = {"phone": "0900003016", "password": "Wrong-1234"}
    codes = [(await client.post("/api/auth/token", json=body)).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]
