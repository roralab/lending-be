"""eKYC, profile, documents and onboarding submission (design sections 6.2, 6.3, 7.1).

The persona-driven eKYC recognises a persona from a token in the uploaded file name, so these
tests drive known outcomes with names like ``an-id-front.png``. Business date is 2026-11-15.
"""

from __future__ import annotations

import io
import time
from datetime import timedelta

import pytest
from fastapi import UploadFile
from httpx import AsyncClient, Response
from PIL import Image
from sqlmodel import select
from starlette.datastructures import Headers

from lendflow.core import businessdate, db
from lendflow.core.errors import ApiException
from lendflow.core.storage import get_object_store, sign_path
from lendflow.domains.customer import ekyc, onboarding
from lendflow.models.customer import Customer
from lendflow.models.outbox import OutboxEntry

PASSWORD = "Password1"
CODE = "123456"


def _img(fmt: str = "PNG", size: tuple[int, int] = (800, 500)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (90, 120, 150)).save(buf, format=fmt)
    return buf.getvalue()


_PDF = b"%PDF-1.4\n% a tiny pdf for the sniffer\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


async def _auth(client: AsyncClient, phone: str) -> dict[str, str]:
    """Register + verify + sign in; returns an auth header for a PHONE_VERIFIED customer."""
    reg = await client.post(
        "/api/auth/register",
        json={"phone": phone, "email": "a@b.com", "password": PASSWORD, "acceptTerms": True},
    )
    cid = reg.json()["challengeId"]
    await client.post("/api/auth/otp/verify", json={"challengeId": cid, "code": CODE})
    token = await client.post("/api/auth/token", json={"phone": phone, "password": PASSWORD})
    return {"Authorization": f"Bearer {token.json()['accessToken']}"}


async def _id_card(client: AsyncClient, headers: dict, persona: str) -> Response:
    files = {
        "front": (f"{persona}-id-front.png", _img(), "image/png"),
        "back": (f"{persona}-id-back.png", _img(), "image/png"),
    }
    return await client.post("/api/ekyc/id-card", files=files, headers=headers)


async def _pass_ekyc(client: AsyncClient, headers: dict, persona: str = "an") -> None:
    await _id_card(client, headers, persona)
    await client.post("/api/ekyc/id-card/confirm", json={}, headers=headers)
    selfie = {"selfie": (f"{persona}-selfie.png", _img(), "image/png")}
    await client.post("/api/ekyc/selfie", files=selfie, headers=headers)


@pytest.mark.asyncio
async def test_id_card_reads_persona(client: AsyncClient):
    headers = await _auth(client, "0900000001")
    response = await _id_card(client, headers, "an")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["idCard"]["ocr"]["fullName"] == "NGUYEN VAN AN"
    assert body["idCard"]["confirmed"] is False
    assert body["selfie"] is None


@pytest.mark.asyncio
async def test_unreadable_then_manual_entry(client: AsyncClient):
    headers = await _auth(client, "0900000002")
    # A file name with no persona token is "unreadable".
    files = {
        "front": ("random-front.png", _img(), "image/png"),
        "back": ("random-back.png", _img(), "image/png"),
    }
    first = await client.post("/api/ekyc/id-card", files=files, headers=headers)
    assert first.status_code == 422
    assert first.json()["error"]["code"] == "OCR_UNREADABLE"
    assert first.json()["error"]["details"]["canEnterManually"] is False

    second = await client.post("/api/ekyc/id-card", files=files, headers=headers)
    assert second.json()["error"]["details"]["canEnterManually"] is True

    manual = await client.post(
        "/api/ekyc/id-card/manual",
        json={
            "fullName": "Tran Van Manual",
            "idNumber": "012345678901",
            "dateOfBirth": "1990-01-01",
            "gender": "MALE",
            "expiryDate": "2035-01-01",
            "address": "1 Nguyen Hue, District 1, Ho Chi Minh City",
        },
        headers=headers,
    )
    assert manual.status_code == 200, manual.text
    body = manual.json()
    assert body["idCard"]["manualData"] is True
    assert body["idCard"]["confirmed"] is True
    assert "MANUAL_DATA" in body["reviewFlags"]


@pytest.mark.asyncio
async def test_id_expired(client: AsyncClient):
    headers = await _auth(client, "0900000003")
    response = await _id_card(client, headers, "dung")  # expiry 2025-03-01
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "ID_EXPIRED"


@pytest.mark.asyncio
async def test_age_not_eligible(client: AsyncClient):
    headers = await _auth(client, "0900000004")
    response = await _id_card(client, headers, "ha")  # born 2007 -> 19 on 2026-11-15
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "AGE_NOT_ELIGIBLE"


@pytest.mark.asyncio
async def test_face_mismatch_then_lock(client: AsyncClient):
    headers = await _auth(client, "0900000005")
    await _id_card(client, headers, "chi")  # face score 45
    await client.post("/api/ekyc/id-card/confirm", json={}, headers=headers)
    selfie = {"selfie": ("chi-selfie.png", _img(), "image/png")}
    for _ in range(2):
        fail = await client.post("/api/ekyc/selfie", files=selfie, headers=headers)
        assert fail.status_code == 422
        assert fail.json()["error"]["code"] == "FACE_MISMATCH"
    locked = await client.post("/api/ekyc/selfie", files=selfie, headers=headers)
    assert locked.status_code == 423
    assert locked.json()["error"]["code"] == "EKYC_LOCKED"


@pytest.mark.asyncio
async def test_face_review_flag(client: AsyncClient):
    headers = await _auth(client, "0900000006")
    await _id_card(client, headers, "binh")  # face score 72 -> passes but flagged
    await client.post("/api/ekyc/id-card/confirm", json={}, headers=headers)
    selfie = {"selfie": ("binh-selfie.png", _img(), "image/png")}
    response = await client.post("/api/ekyc/selfie", files=selfie, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["selfie"]["passed"] is True
    assert "FACE_REVIEW" in response.json()["reviewFlags"]


@pytest.mark.asyncio
async def test_image_too_small_rejected(client: AsyncClient):
    headers = await _auth(client, "0900000007")
    files = {
        "front": ("an-id-front.png", _img(size=(400, 300)), "image/png"),
        "back": ("an-id-back.png", _img(), "image/png"),
    }
    response = await client.post("/api/ekyc/id-card", files=files, headers=headers)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "IMAGE_TOO_SMALL"


@pytest.mark.asyncio
async def test_full_onboarding_submits_event(client: AsyncClient):
    headers = await _auth(client, "0900000008")
    await _pass_ekyc(client, headers, "an")

    profile = await client.put(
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
    assert profile.status_code == 200, profile.text
    assert profile.json()["status"] == "EKYC_PASSED"
    assert profile.json()["requiredDocTypes"] == ["INCOME_PROOF"]

    doc = await client.post(
        "/api/documents",
        data={"type": "INCOME_PROOF"},
        files={"file": ("payslip.pdf", _PDF, "application/pdf")},
        headers=headers,
    )
    assert doc.status_code == 201, doc.text

    submit = await client.post("/api/onboarding/submit", headers=headers)
    assert submit.status_code == 200, submit.text
    assert submit.json()["status"] == "UNDER_REVIEW"
    assert submit.json()["syncing"] is True

    async with db.new_session() as session:
        rows = (await session.exec(select(OutboxEntry))).all()
    assert any(r.event_type == "customer.onboarding_submitted" for r in rows)


@pytest.mark.asyncio
async def test_date_that_does_not_exist_is_refused(client: AsyncClient):
    headers = await _auth(client, "0900000020")
    await _id_card(client, headers, "an")
    for date_of_birth in ("1990-02-30", "1990-13-01"):
        response = await client.post(
            "/api/ekyc/id-card/confirm", json={"dateOfBirth": date_of_birth}, headers=headers
        )
        assert response.status_code == 422, response.text
        assert list(response.json()["error"]["fields"]) == ["dateOfBirth"]


# SQLite has one connection here, so requests cannot really overlap. These tests hold on to a
# customer read before the other requests, which is what an overlapping request has in its hands.


async def _customer(session, phone: str) -> Customer:
    return (await session.exec(select(Customer).where(Customer.phone == phone))).one()


def _wrong_selfie() -> UploadFile:
    return UploadFile(
        io.BytesIO(_img()),
        filename="chi-selfie.png",
        headers=Headers({"content-type": "image/png"}),
    )


@pytest.mark.asyncio
async def test_selfie_counts_failures_of_overlapping_requests(client: AsyncClient):
    headers = await _auth(client, "0900000021")
    await _id_card(client, headers, "chi")  # face score 45
    await client.post("/api/ekyc/id-card/confirm", json={}, headers=headers)
    async with db.new_session() as session:
        read_before = await _customer(session, "0900000021")
        for _ in range(3):
            selfie = {"selfie": ("chi-selfie.png", _img(), "image/png")}
            await client.post("/api/ekyc/selfie", files=selfie, headers=headers)
        with pytest.raises(ApiException) as refused:
            await ekyc.upload_selfie(session, read_before, _wrong_selfie())
    assert refused.value.code == "EKYC_LOCKED"


@pytest.mark.asyncio
async def test_unlock_does_not_reset_failures_of_overlapping_requests(client: AsyncClient):
    headers = await _auth(client, "0900000022")
    await _id_card(client, headers, "chi")
    await client.post("/api/ekyc/id-card/confirm", json={}, headers=headers)
    selfie = {"selfie": ("chi-selfie.png", _img(), "image/png")}
    for _ in range(3):
        await client.post("/api/ekyc/selfie", files=selfie, headers=headers)
    async with db.new_session() as session:
        customer = await _customer(session, "0900000022")
        customer.locked_until = businessdate.today() - timedelta(days=1)
        session.add(customer)
        await session.commit()

    async with db.new_session() as session:
        read_before = await _customer(session, "0900000022")
        await client.post("/api/ekyc/selfie", files=selfie, headers=headers)
        assert await ekyc.unlock_if_due(session, read_before) is False
        assert read_before.face_failure_count == 1


@pytest.mark.asyncio
async def test_overlapping_submit_is_refused(client: AsyncClient):
    headers = await _auth(client, "0900000023")
    await _pass_ekyc(client, headers, "an")
    await client.put(
        "/api/profile",
        json={
            "employmentType": "OTHER",
            "occupation": "Freelancer",
            "monthlyIncome": 20_000_000,
            "currentAddressSameAsId": True,
        },
        headers=headers,
    )
    await client.post(
        "/api/documents",
        data={"type": "INCOME_PROOF"},
        files={"file": ("payslip.pdf", _PDF, "application/pdf")},
        headers=headers,
    )
    async with db.new_session() as session:
        read_before = await _customer(session, "0900000023")
        first = await client.post("/api/onboarding/submit", headers=headers)
        assert first.status_code == 200, first.text
        with pytest.raises(ApiException) as refused:
            await onboarding.submit(session, read_before)
        assert refused.value.code == "INVALID_TRANSITION"
        entries = (await session.exec(select(OutboxEntry))).all()
    assert [e.event_type for e in entries].count("customer.onboarding_submitted") == 1


@pytest.mark.asyncio
async def test_submit_blocked_without_documents(client: AsyncClient):
    headers = await _auth(client, "0900000009")
    await _pass_ekyc(client, headers, "an")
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
    submit = await client.post("/api/onboarding/submit", headers=headers)
    assert submit.status_code == 422
    assert submit.json()["error"]["code"] == "DOCS_MISSING"


@pytest.mark.asyncio
async def test_document_wrong_type_and_infected(client: AsyncClient):
    headers = await _auth(client, "0900000010")
    await _pass_ekyc(client, headers, "an")
    # A .pdf content type with image bytes is caught by the sniffer.
    wrong = await client.post(
        "/api/documents",
        data={"type": "INCOME_PROOF"},
        files={"file": ("x.pdf", _img(), "application/pdf")},
        headers=headers,
    )
    assert wrong.status_code == 422
    assert wrong.json()["error"]["code"] == "DOC_TYPE"

    eicar = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    infected = await client.post(
        "/api/documents",
        data={"type": "INCOME_PROOF"},
        files={"file": ("virus.pdf", b"%PDF-1.4\n" + eicar, "application/pdf")},
        headers=headers,
    )
    assert infected.status_code == 422
    assert infected.json()["error"]["code"] == "DOC_INFECTED"


@pytest.mark.asyncio
async def test_duplicate_document_rejected(client: AsyncClient):
    headers = await _auth(client, "0900000011")
    await _pass_ekyc(client, headers, "an")
    first = await client.post(
        "/api/documents",
        data={"type": "INCOME_PROOF"},
        files={"file": ("payslip.pdf", _PDF, "application/pdf")},
        headers=headers,
    )
    assert first.status_code == 201
    dup = await client.post(
        "/api/documents",
        data={"type": "INCOME_PROOF"},
        files={"file": ("payslip.pdf", _PDF, "application/pdf")},
        headers=headers,
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "DOC_DUPLICATE"


@pytest.mark.asyncio
async def test_file_route_requires_valid_signature(client: AsyncClient):
    object_path = "CUS-000001/ekyc/sample.png"
    await get_object_store().put(object_path, _img(), "image/png")

    unsigned = await client.get(f"/api/files/{object_path}")
    assert unsigned.status_code == 403
    assert unsigned.json()["error"]["code"] == "FILE_LINK_INVALID"

    exp = int(time.time()) + 3600
    sig = sign_path(object_path, exp)
    ok = await client.get(f"/api/files/{object_path}?exp={exp}&sig={sig}")
    assert ok.status_code == 200
    assert ok.headers["content-type"] == "image/png"
