"""Secured loans: the appraisal, the loan-to-value and the security over the collateral.

Design sections 6.10 and 7.4. Business date starts on Sunday 2026-11-15.
"""

from __future__ import annotations

from datetime import date

import pytest
from httpx import AsyncClient
from sqlmodel import delete

from lendflow import daily
from lendflow.core import db
from lendflow.domains.banker import appraisals
from lendflow.models.appraisal import Appraisal
from tests.test_banker import _decide, _staff
from tests.test_contracts import BOTH, CHECKER, MAKER, _disburse, _drain, _sign, _verified

PAPERS = {
    "PROPERTY": ("LAND_USE_CERTIFICATE", "PROPERTY_PHOTOS"),
    "CAR": ("VEHICLE_REGISTRATION", "VEHICLE_PHOTOS", "VEHICLE_INSURANCE"),
}


async def _secured(
    client: AsyncClient,
    headers: dict,
    *,
    amount: int = 300_000_000,
    kind: str = "PROPERTY",
    term: int = 84,
    year: int | None = None,
):
    ids = []
    for doc_type in PAPERS[kind]:
        uploaded = await client.post(
            "/api/documents",
            data={"type": doc_type},
            files={
                "file": (f"{doc_type}.pdf", b"%PDF-1.4 " + doc_type.encode(), "application/pdf")
            },
            headers=headers,
        )
        ids.append(uploaded.json().get("id"))
    return await client.post(
        "/api/loans",
        json={
            "product": "SL",
            "amount": amount,
            "termMonths": term,
            "purpose": "Business",
            "collateral": {
                "type": kind,
                "description": "Registered to the borrower",
                "estimatedValue": 2_000_000_000,
                "ownership": "SOLE",
                "manufactureYear": year,
                "documentIds": ids,
            },
        },
        headers=headers,
    )


async def _in_appraisal(client: AsyncClient, phone: str, **loan) -> tuple[dict, str, dict]:
    """A secured application waiting for its valuation: (customer, application id, the job)."""
    headers = await _verified(client, phone)
    created = await _secured(client, headers, **loan)
    assert created.status_code == 200, created.text
    await _drain()
    appraiser = await _staff(client, "appraiser1")
    jobs = (await client.get("/api/appraisals", headers=appraiser)).json()
    return headers, created.json()["id"], jobs[-1]


async def _value(client: AsyncClient, job: dict, **result):
    appraiser = await _staff(client, "appraiser1")
    body = {"outcome": "APPRAISED", **result}
    answer = await client.post(f"/api/appraisals/{job['id']}/result", json=body, headers=appraiser)
    await _drain()
    return answer


async def _signed_contract(client: AsyncClient, phone: str) -> tuple[dict, str, str]:
    headers, application_id, job = await _in_appraisal(client, phone)
    assert (await _value(client, job, value=2_000_000_000)).status_code == 200
    manager = await _staff(client, "credit.manager1")
    approved = await _decide(client, application_id, manager, decision="APPROVED")
    assert approved.status_code == 200, approved.text
    await _drain()
    contract_no = (await client.get("/api/contracts", headers=headers)).json()[0]["contractNo"]
    assert (await _sign(client, headers, contract_no)).status_code == 200
    return headers, contract_no, job["collateralId"]


async def _collateral(client: AsyncClient, headers: dict, application_id: str) -> dict:
    loan = await client.get(f"/api/loans/{application_id}", headers=headers)
    return loan.json()["collateral"]


# ---------------- the appraisal job ----------------


@pytest.mark.asyncio
async def test_secured_loan_opens_a_job_for_the_appraiser(client: AsyncClient):
    headers, application_id, job = await _in_appraisal(client, "0900006001")
    assert job["status"] == "UNDER_APPRAISAL"
    assert job["declaredValue"] == 2_000_000_000
    assert (job["dueOn"], job["slaBreached"]) == ("2026-11-18", False)  # 3 working days
    assert {d["type"] for d in job["documents"]} == set(PAPERS["PROPERTY"])
    assert all(d["url"] for d in job["documents"])
    assert (await _collateral(client, headers, application_id))["status"] == "UNDER_APPRAISAL"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "value", "highest", "valid_until"),
    [
        ("PROPERTY", 1_850_000_000, 1_290_000_000, "2027-05-15"),
        ("CAR", 755_000_000, 450_000_000, "2027-02-15"),
    ],
)
async def test_value_sets_the_highest_loan(
    client: AsyncClient, kind: str, value: int, highest: int, valid_until: str
):
    headers, application_id, job = await _in_appraisal(
        client, "0900006002", kind=kind, year=2024 if kind == "CAR" else None
    )
    done = (await _value(client, job, value=value, note="Seen on site")).json()
    assert (done["maxAmount"], done["validUntil"]) == (highest, valid_until)
    assert done["appraiser"] == "appraiser1"
    seen = await _collateral(client, headers, application_id)
    assert (seen["status"], seen["appraisal"]["value"]) == ("APPRAISED", value)

    again = await _value(client, job, value=value)
    assert again.status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("result", "field"),
    [
        ({"value": 0}, "value"),
        ({"value": None}, "value"),
        ({"outcome": "REJECTED", "rejectionReason": " "}, "rejectionReason"),
        ({"outcome": "MAYBE"}, "outcome"),
    ],
)
async def test_result_needs_its_details(client: AsyncClient, result: dict, field: str):
    _, _, job = await _in_appraisal(client, "0900006003")
    refused = await _value(client, job, **result)
    assert refused.status_code == 422
    assert field in refused.json()["error"]["fields"]


@pytest.mark.asyncio
async def test_refused_collateral_blocks_the_loan(client: AsyncClient):
    headers, application_id, job = await _in_appraisal(client, "0900006004")
    await _value(client, job, outcome="REJECTED", rejectionReason="In dispute")
    seen = await _collateral(client, headers, application_id)
    assert (seen["status"], seen["rejectionReason"]) == ("REJECTED", "In dispute")
    manager = await _staff(client, "credit.manager1")
    blocked = await _decide(client, application_id, manager, decision="APPROVED")
    assert blocked.json()["error"]["code"] == "COLLATERAL_NOT_APPRAISED"


@pytest.mark.asyncio
async def test_only_the_appraiser_may_answer(client: AsyncClient):
    headers, _, job = await _in_appraisal(client, "0900006005")
    officer = await _staff(client, "credit.officer1")
    path = f"/api/appraisals/{job['id']}"
    assert (await client.get(path, headers=officer)).status_code == 200
    body = {"outcome": "APPRAISED", "value": 1}
    assert (await client.post(f"{path}/result", json=body, headers=officer)).status_code == 403
    assert (await client.get(path, headers=headers)).status_code == 403


@pytest.mark.asyncio
async def test_withdrawing_drops_the_job(client: AsyncClient):
    headers, application_id, job = await _in_appraisal(client, "0900006006")
    await client.post(f"/api/loans/{application_id}/withdraw", headers=headers)
    await _drain()
    assert (await _value(client, job, value=1_000_000_000)).status_code == 409


@pytest.mark.asyncio
async def test_job_is_opened_for_applications_already_waiting(client: AsyncClient):
    _, _, job = await _in_appraisal(client, "0900006007")
    async with db.new_session() as session:
        await session.exec(delete(Appraisal))
        await session.commit()
        assert await appraisals.open_missing(session) == 1
        await session.commit()
        assert await appraisals.open_missing(session) == 0
    appraiser = await _staff(client, "appraiser1")
    jobs = (await client.get("/api/appraisals", headers=appraiser)).json()
    assert [j["collateralId"] for j in jobs] == [job["collateralId"]]


@pytest.mark.asyncio
@pytest.mark.parametrize(("year", "status"), [(2016, 200), (2015, 422), (2027, 422)])
async def test_car_of_exactly_ten_years_is_the_oldest_accepted(
    client: AsyncClient, year: int, status: int
):
    headers = await _verified(client, "0900006008")
    created = await _secured(client, headers, kind="CAR", year=year)
    assert created.status_code == status, created.text
    if status == 422:
        assert "collateral.manufactureYear" in created.json()["error"]["fields"]


# ---------------- deciding a secured loan ----------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {"decision": "APPROVED"},
        {"decision": "COUNTER_OFFERED", "amount": 200_000_000, "termMonths": 84},
    ],
)
async def test_nothing_is_granted_before_the_valuation(client: AsyncClient, body: dict):
    _, application_id, _ = await _in_appraisal(client, "0900006010")
    manager = await _staff(client, "credit.manager1")
    blocked = await _decide(client, application_id, manager, **body)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "COLLATERAL_NOT_APPRAISED"


@pytest.mark.asyncio
async def test_loan_to_value_limit_is_inclusive(client: AsyncClient):
    _, application_id, job = await _in_appraisal(client, "0900006011", amount=300_000_000)
    await _value(client, job, value=420_000_000)  # 70% is 294M, rounded down to 290M
    manager = await _staff(client, "credit.manager1")
    detail = (await client.get(f"/api/applications/{application_id}", headers=manager)).json()
    assert detail["maxApprovableAmount"] == 290_000_000
    assert detail["summary"]["collateralStatus"] == "APPRAISED"

    over = await _decide(client, application_id, manager, decision="APPROVED")
    assert over.json()["error"]["code"] == "LTV_EXCEEDED"
    offer = {"decision": "COUNTER_OFFERED", "amount": 290_000_000, "termMonths": 84}
    assert (await _decide(client, application_id, manager, **offer)).status_code == 200


@pytest.mark.asyncio
async def test_valuation_expires_after_its_last_day(client: AsyncClient):
    headers, application_id, job = await _in_appraisal(client, "0900006012", kind="CAR", year=2024)
    await _value(client, job, value=2_000_000_000)
    await daily.move_to(date(2027, 2, 15))
    await _drain()
    assert (await _collateral(client, headers, application_id))["status"] == "APPRAISED"
    await daily.move_to(date(2027, 2, 16))
    await _drain()
    assert (await _collateral(client, headers, application_id))["status"] == "EXPIRED"


# ---------------- the security ----------------


@pytest.mark.asyncio
async def test_security_from_registration_to_release(client: AsyncClient):
    headers, contract_no, collateral_id = await _signed_contract(client, "0900006020")
    path = f"/api/contracts/{contract_no}"
    refused = await client.post(f"{path}/disbursements", json={}, headers=MAKER)
    assert refused.json()["error"]["code"] == "COLLATERAL_NOT_PLEDGED"

    waiting = (await client.get("/api/pledges", headers=MAKER)).json()
    assert [(p["collateralId"], p["status"]) for p in waiting] == [(collateral_id, "APPRAISED")]

    body = {"registrationNo": "ABC", "registeredOn": "2026-11-15", "note": "Counter 4"}
    for change in ({"registrationNo": "AB"}, {"registeredOn": "2026-11-16"}):
        wrong = await client.post(
            f"{path}/collateral/pledge", json={**body, **change}, headers=MAKER
        )
        assert wrong.status_code == 422
    registered = await client.post(f"{path}/collateral/pledge", json=body, headers=BOTH)
    assert registered.status_code == 200, registered.text
    assert registered.json()["status"] == "PENDING_PLEDGE"
    assert registered.json()["note"] == "Counter 4"

    own = await client.post(f"/api/pledges/{collateral_id}/confirm", json={}, headers=BOTH)
    assert own.json()["error"]["code"] == "MAKER_CHECKER_SAME"
    confirmed = await client.post(f"/api/pledges/{collateral_id}/confirm", json={}, headers=CHECKER)
    assert confirmed.json()["status"] == "PLEDGED"
    assert (await client.get("/api/pledges", headers=MAKER)).json() == []
    await _drain()

    await _disburse(client, contract_no)
    early = await client.post(f"{path}/collateral/release", json={}, headers=MAKER)
    assert early.status_code == 409  # still running
    assert (await client.post(f"{path}/settle", headers=MAKER)).status_code == 200
    detail = (await client.get(path, headers=MAKER)).json()
    assert detail["collateral"]["releaseDueOn"] == "2026-11-20"  # 5 working days

    released = await client.post(f"{path}/collateral/release", json={}, headers=MAKER)
    assert released.json()["status"] == "RELEASED"
    await _drain()
    mine = (await client.get(path, headers=headers)).json()["collateral"]
    assert (mine["status"], mine["pledge"]["registrationNo"]) == ("RELEASED", "ABC")


@pytest.mark.asyncio
async def test_old_valuation_does_not_disturb_a_registered_security(client: AsyncClient):
    _, contract_no, collateral_id = await _signed_contract(client, "0900006021")
    path = f"/api/contracts/{contract_no}"
    await client.post(f"{path}/collateral/pledge", json={"registrationNo": "REG-1"}, headers=MAKER)
    await client.post(f"/api/pledges/{collateral_id}/confirm", json={}, headers=CHECKER)
    await _drain()
    await daily.move_to(date(2027, 5, 17))
    await _drain()
    detail = (await client.get(path, headers=MAKER)).json()
    assert detail["collateral"]["status"] == "PLEDGED"
    assert detail["summary"]["collateralPending"] is False
