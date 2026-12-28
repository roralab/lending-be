"""eKYC as seen from app A (design section 6.2).

The OCR, face match and AML lookups are simulated by the banker side (``ekyc_sim``); A keeps the
state machine, the counters and the 24-hour lock. Ported from the Java ``EkycService``.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from fastapi import UploadFile
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import businessdate, scanner, uploads
from lendflow.core.dates import age_on, is_iso_date
from lendflow.core.errors import ApiException
from lendflow.core.formatting import date_text
from lendflow.core.messages import msg
from lendflow.core.storage import get_object_store
from lendflow.domains.banker import BankerUnavailable, ekyc_sim
from lendflow.domains.customer import repo, rules
from lendflow.domains.customer.enums import OnboardingStatus
from lendflow.domains.customer.schemas import ConfirmIdRequest, ManualIdRequest
from lendflow.models.customer import Customer
from lendflow.models.ekyc_attempt import EkycAttempt

log = logging.getLogger(__name__)


def require_status(customer: Customer, *allowed: str) -> None:
    if customer.status not in allowed:
        raise ApiException.invalid_transition(customer.status)


async def _record(
    session: AsyncSession,
    customer_id: str,
    kind: str,
    outcome: str,
    reason: str | None,
    score: int | None,
    file_name: str | None,
    ocr: dict | None,
) -> None:
    session.add(
        EkycAttempt(
            customer_id=customer_id,
            kind=kind,
            outcome=outcome,
            reason_code=reason,
            face_score=score,
            file_name=file_name,
            ocr_data=ocr,
            created_at=datetime.now(UTC),
        )
    )


async def _store(customer: Customer, kind: str, file: UploadFile, content: bytes) -> str:
    # An ID photo goes through the same scan as any other upload; nothing dirty is written.
    if scanner.scan(kind, content) == "INFECTED":
        raise ApiException(
            422, "DOC_INFECTED", msg("DOC_INFECTED"), fields={kind: msg("DOC_INFECTED")}
        )
    extension = "png" if file.content_type == "image/png" else "jpg"
    path = f"{customer.id}/ekyc/{kind}-{uuid4()}.{extension}"
    return await get_object_store().put(path, content, str(file.content_type))


def _check_eligibility(ocr: dict[str, str]) -> None:
    today = businessdate.today()
    if date.fromisoformat(ocr["expiryDate"]) < today:
        raise ApiException.code_(422, "ID_EXPIRED")
    age = age_on(date.fromisoformat(ocr["dateOfBirth"]), today)
    if age < rules.MIN_AGE or age > rules.MAX_AGE:
        raise ApiException.code_(422, "AGE_NOT_ELIGIBLE")


def _validate_ocr(
    full_name: str | None,
    id_number: str | None,
    date_of_birth: str | None,
    expiry_date: str | None,
    address: str | None,
    gender: str | None,
) -> dict[str, str]:
    fields: dict[str, str] = {}
    name = (full_name or "").strip().upper()
    if len(name) < 2:
        fields["fullName"] = msg("FULL_NAME_REQUIRED")
    idn = (id_number or "").strip()
    if not rules.ID_NUMBER.match(idn):
        fields["idNumber"] = msg("ID_NUMBER_INVALID")
    if date_of_birth is None or not is_iso_date(date_of_birth):
        fields["dateOfBirth"] = msg("DOB_REQUIRED")
    if expiry_date is None or not is_iso_date(expiry_date):
        fields["expiryDate"] = msg("EXPIRY_REQUIRED")
    full_address = (address or "").strip()
    if len(full_address) < 10:
        fields["address"] = msg("ID_ADDRESS_REQUIRED")
    if fields:
        raise ApiException.validation(fields)
    return {
        "fullName": name,
        "idNumber": idn,
        "dateOfBirth": date_of_birth or "",
        "gender": "FEMALE" if gender == "FEMALE" else "MALE",
        "expiryDate": expiry_date or "",
        "address": full_address,
    }


def _unlock_due(customer: Customer) -> bool:
    return (
        customer.status == OnboardingStatus.EKYC_LOCKED
        and customer.locked_until is not None
        and customer.locked_until <= businessdate.today()
    )


async def unlock_if_due(session: AsyncSession, customer: Customer) -> bool:
    """Release the 24-hour lock once the business date has moved on (design section 7.1)."""
    if not _unlock_due(customer):
        return False
    # Another request may have released it already, and failures may have been counted since.
    await repo.lock_customer(session, customer)
    if not _unlock_due(customer):
        return False
    customer.status = OnboardingStatus.PHONE_VERIFIED
    customer.locked_until = None
    customer.face_failure_count = 0
    customer.face_failure_date = businessdate.today()
    session.add(customer)
    await session.commit()
    return True


async def _require_unlocked(session: AsyncSession, customer: Customer) -> None:
    await unlock_if_due(session, customer)
    if customer.status == OnboardingStatus.EKYC_LOCKED:
        raise ApiException(
            423, "EKYC_LOCKED", msg("EKYC_LOCKED", until=date_text(customer.locked_until))
        )


async def upload_id_card(
    session: AsyncSession, customer: Customer, front: UploadFile, back: UploadFile
) -> Customer:
    await _require_unlocked(session, customer)
    require_status(customer, OnboardingStatus.PHONE_VERIFIED)
    front_bytes = await uploads.image(front, "front", "ID_FRONT_REQUIRED")
    back_bytes = await uploads.image(back, "back", "ID_BACK_REQUIRED")
    front_path = await _store(customer, "id-front", front, front_bytes)
    back_path = await _store(customer, "id-back", back, back_bytes)

    try:
        response = ekyc_sim.read_id_card(front.filename, customer.id)
    except BankerUnavailable:
        # B is slow or down: let the customer type the details and flag the case for a banker.
        customer.ocr_failures = max(customer.ocr_failures + 1, rules.OCR_FAILURES_BEFORE_MANUAL)
        session.add(customer)
        await _record(
            session,
            customer.id,
            "ID_CARD",
            "FAILED",
            "EKYC_UNAVAILABLE",
            None,
            front.filename,
            None,
        )
        await session.commit()
        raise ApiException(
            422,
            "OCR_UNREADABLE",
            msg("OCR_MANUAL_ALLOWED"),
            details={"ocrFailures": customer.ocr_failures, "canEnterManually": True},
        ) from None

    if not response.readable:
        customer.ocr_failures += 1
        session.add(customer)
        await _record(
            session, customer.id, "ID_CARD", "FAILED", "OCR_UNREADABLE", None, front.filename, None
        )
        await session.commit()
        manual = customer.ocr_failures >= rules.OCR_FAILURES_BEFORE_MANUAL
        raise ApiException(
            422,
            "OCR_UNREADABLE",
            msg("OCR_MANUAL_ALLOWED") if manual else msg("OCR_UNREADABLE"),
            details={"ocrFailures": customer.ocr_failures, "canEnterManually": manual},
        )

    ocr = response.ocr or {}
    _check_eligibility(ocr)
    customer.persona = response.persona
    customer.aml_result = response.aml_result or "CLEAR"
    customer.id_card = {
        "ocr": ocr,
        "extracted": ocr,
        "manualData": False,
        "confirmed": False,
        "frontFileName": front.filename,
        "backFileName": back.filename,
        "frontObjectPath": front_path,
        "backObjectPath": back_path,
    }
    customer.selfie = None
    customer.remove_flag("MANUAL_DATA")
    customer.remove_flag("DATA_EDITED")
    session.add(customer)
    await _record(session, customer.id, "ID_CARD", "PASSED", None, None, front.filename, ocr)
    await session.commit()
    log.info("ekyc id card read customerId=%s persona=%s", customer.id, customer.persona)
    return customer


async def enter_manually(
    session: AsyncSession, customer: Customer, request: ManualIdRequest
) -> Customer:
    require_status(customer, OnboardingStatus.PHONE_VERIFIED)
    if customer.ocr_failures < rules.OCR_FAILURES_BEFORE_MANUAL:
        raise ApiException.conflict("INVALID_TRANSITION")
    ocr = _validate_ocr(
        request.full_name,
        request.id_number,
        request.date_of_birth,
        request.expiry_date,
        request.address,
        request.gender,
    )
    _check_eligibility(ocr)
    customer.persona = None
    customer.aml_result = "CLEAR"
    customer.id_card = {
        "ocr": ocr,
        "extracted": None,
        "manualData": True,
        "confirmed": True,
        "frontFileName": "manual-entry",
        "backFileName": "manual-entry",
        "frontObjectPath": None,
        "backObjectPath": None,
    }
    customer.add_flag("MANUAL_DATA")
    session.add(customer)
    await _record(
        session, customer.id, "ID_CARD", "MANUAL", "MANUAL_DATA", None, "manual-entry", ocr
    )
    await session.commit()
    return customer


async def confirm(session: AsyncSession, customer: Customer, request: ConfirmIdRequest) -> Customer:
    require_status(customer, OnboardingStatus.PHONE_VERIFIED)
    if customer.id_card is None:
        raise ApiException.conflict("INVALID_TRANSITION")
    current = customer.id_card["ocr"]
    ocr = _validate_ocr(
        request.full_name if request.full_name is not None else current["fullName"],
        current["idNumber"],
        request.date_of_birth if request.date_of_birth is not None else current["dateOfBirth"],
        current["expiryDate"],
        current["address"],
        current["gender"],
    )
    _check_eligibility(ocr)
    extracted = customer.id_card.get("extracted")
    edited = extracted is not None and (
        ocr["fullName"] != extracted["fullName"] or ocr["dateOfBirth"] != extracted["dateOfBirth"]
    )
    customer.id_card = {**customer.id_card, "ocr": ocr, "confirmed": True}
    customer.remove_flag("DATA_EDITED")
    if edited:
        customer.add_flag("DATA_EDITED")
    session.add(customer)
    await session.commit()
    return customer


async def upload_selfie(session: AsyncSession, customer: Customer, selfie: UploadFile) -> Customer:
    # First, because lifting an old lock commits, and that would let go of the row.
    await unlock_if_due(session, customer)
    await repo.lock_customer(session, customer)
    await _require_unlocked(session, customer)
    require_status(customer, OnboardingStatus.PHONE_VERIFIED)
    if customer.id_card is None or not customer.id_card.get("confirmed"):
        raise ApiException.conflict("INVALID_TRANSITION")
    content = await uploads.image(selfie, "selfie", "SELFIE_REQUIRED")
    path = await _store(customer, "selfie", selfie, content)

    try:
        score = ekyc_sim.match_face(selfie.filename, customer.persona, customer.id)
    except BankerUnavailable:
        raise ApiException(503, "EKYC_UNAVAILABLE", msg("SERVER")) from None

    today = businessdate.today()
    if customer.face_failure_date != today:
        customer.face_failure_date = today
        customer.face_failure_count = 0

    if score < rules.FACE_FAIL_BELOW:
        customer.face_failure_count += 1
        customer.selfie = {"faceScore": score, "passed": False, "objectPath": path}
        await _record(
            session, customer.id, "SELFIE", "FAILED", "FACE_MISMATCH", score, selfie.filename, None
        )
        if customer.face_failure_count >= rules.MAX_FACE_FAILURES_PER_DAY:
            customer.status = OnboardingStatus.EKYC_LOCKED
            customer.locked_until = today + timedelta(days=1)
            session.add(customer)
            await session.commit()
            raise ApiException(
                423,
                "EKYC_LOCKED",
                msg("EKYC_LOCKED", until=date_text(customer.locked_until)),
                details={"faceScore": score},
            )
        session.add(customer)
        await session.commit()
        raise ApiException(
            422,
            "FACE_MISMATCH",
            msg(
                "FACE_MISMATCH", left=rules.MAX_FACE_FAILURES_PER_DAY - customer.face_failure_count
            ),
            details={"faceScore": score},
        )

    customer.selfie = {"faceScore": score, "passed": True, "objectPath": path}
    customer.remove_flag("FACE_REVIEW")
    if score < rules.FACE_REVIEW_BELOW:
        customer.add_flag("FACE_REVIEW")
    customer.status = OnboardingStatus.EKYC_PASSED
    session.add(customer)
    await _record(session, customer.id, "SELFIE", "PASSED", None, score, selfie.filename, None)
    await session.commit()
    log.info(
        "ekyc passed customerId=%s faceScore=%d flags=%s", customer.id, score, customer.review_flags
    )
    return customer
