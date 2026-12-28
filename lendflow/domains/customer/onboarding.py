"""Personal details, document checks and handing the case to B.

Design sections 6.3 and 7.1, events 1 and 2. Ported from the Java ``OnboardingService``. Submission
and resubmission publish to the outbox in the same transaction as the status change, so B is never
told about a change that rolled back.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core.errors import ApiException
from lendflow.core.events import Correlation, publish
from lendflow.core.events import types as event_types
from lendflow.core.messages import msg
from lendflow.domains.customer import repo, rules, views
from lendflow.domains.customer.ekyc import require_status
from lendflow.domains.customer.enums import EmploymentType, OnboardingStatus
from lendflow.domains.customer.schemas import OnboardingView, ProfileInput
from lendflow.models.customer import Customer
from lendflow.models.document import DocumentRecord
from lendflow.models.ekyc_attempt import EkycAttempt

log = logging.getLogger(__name__)

_EMPLOYMENT = {e.value for e in EmploymentType}


def _validate_profile(input_: ProfileInput) -> dict[str, Any]:
    fields: dict[str, str] = {}
    employment = input_.employment_type
    if employment not in _EMPLOYMENT:
        fields["employmentType"] = msg("EMPLOYMENT_REQUIRED")
    occupation = (input_.occupation or "").strip()
    if not 2 <= len(occupation) <= 100:
        fields["occupation"] = msg("OCCUPATION_REQUIRED")
    employer = (input_.employer_name or "").strip()
    if employment == EmploymentType.SALARIED and len(employer) < 2:
        fields["employerName"] = msg("EMPLOYER_REQUIRED")
    income = input_.monthly_income or 0
    if income <= 0:
        fields["monthlyIncome"] = msg("INCOME_REQUIRED")
    debt = input_.existing_monthly_debt if input_.existing_monthly_debt is not None else 0
    if debt < 0:
        fields["existingMonthlyDebt"] = msg("DEBT_INVALID")
    same_address = input_.current_address_same_as_id
    current_address = (input_.current_address or "").strip()
    if not same_address and not 10 <= len(current_address) <= 255:
        fields["currentAddress"] = msg("ADDRESS_INVALID")
    if fields:
        raise ApiException.validation(fields)
    return {
        "employmentType": employment,
        "occupation": occupation,
        "employerName": employer,
        "monthlyIncome": income,
        "existingMonthlyDebt": debt,
        "currentAddressSameAsId": same_address,
        "currentAddress": "" if same_address else current_address,
    }


async def save_profile(
    session: AsyncSession, customer: Customer, input_: ProfileInput
) -> OnboardingView:
    require_status(customer, OnboardingStatus.EKYC_PASSED)
    customer.profile = _validate_profile(input_)
    session.add(customer)
    await session.commit()
    return await views.onboarding_view(session, customer)


async def submit(session: AsyncSession, customer: Customer) -> OnboardingView:
    await repo.lock_customer(session, customer)
    require_status(customer, OnboardingStatus.EKYC_PASSED)
    if customer.profile is None:
        raise ApiException(422, "PROFILE_MISSING", msg("EMPLOYMENT_REQUIRED"))
    files = await repo.onboarding_documents(session, customer.id)
    have = {record.type for record in files}
    missing = [doc for doc in rules.required_onboarding_docs(customer.profile) if doc not in have]
    if missing:
        raise ApiException(
            422, "DOCS_MISSING", msg("DOCS_MISSING"), details={"missing": [str(d) for d in missing]}
        )
    customer.status = OnboardingStatus.UNDER_REVIEW
    customer.submitted_at = datetime.now(UTC)
    customer.syncing = True
    session.add(customer)
    payload = await _submitted_payload(session, customer, files)
    await publish(
        session,
        event_types.CUSTOMER_ONBOARDING_SUBMITTED,
        Correlation(customer_id=customer.id),
        payload,
    )
    await session.commit()
    log.info("onboarding submitted customerId=%s flags=%s", customer.id, customer.review_flags)
    return await views.onboarding_view(session, customer)


async def resubmit(session: AsyncSession, customer: Customer) -> OnboardingView:
    await repo.lock_customer(session, customer)
    require_status(customer, OnboardingStatus.INFO_REQUESTED)
    files = await repo.onboarding_documents(session, customer.id)
    fresh = {record.type for record in files if record.after_info_request}
    requested: list[str] = (customer.info_request or {}).get("docTypes", [])
    missing = [doc for doc in requested if doc not in fresh]
    if missing:
        raise ApiException(
            422, "RESUBMIT_MISSING", msg("RESUBMIT_MISSING"), details={"missing": missing}
        )
    customer.status = OnboardingStatus.UNDER_REVIEW
    customer.submitted_at = datetime.now(UTC)
    customer.syncing = True
    session.add(customer)
    payload = await _submitted_payload(session, customer, files)
    payload["resubmittedDocTypes"] = requested
    payload["infoRequestRound"] = customer.info_request_rounds
    await publish(
        session,
        event_types.CUSTOMER_DOCUMENTS_RESUBMITTED,
        Correlation(customer_id=customer.id),
        payload,
    )
    await session.commit()
    return await views.onboarding_view(session, customer)


async def _submitted_payload(
    session: AsyncSession, customer: Customer, files: list[DocumentRecord]
) -> dict[str, Any]:
    """What A adds to the event for B (design section 2, "information added")."""
    attempts = (
        await session.exec(select(EkycAttempt).where(EkycAttempt.customer_id == customer.id))
    ).all()
    id_card = customer.id_card or {}
    selfie = customer.selfie or {}
    documents = [
        {
            "id": record.id,
            "type": record.type,
            "fileName": record.file_name,
            "objectPath": record.object_path,
            "contentType": record.content_type,
            "size": record.size,
            "afterInfoRequest": record.after_info_request,
            "scanStatus": record.scan_status or "CLEAN",
            "uploadedAt": record.uploaded_at.isoformat() if record.uploaded_at else None,
        }
        for record in files
    ]
    ekyc_images: dict[str, Any] = {}
    if customer.id_card:
        ekyc_images["front"] = id_card.get("frontObjectPath")
        ekyc_images["back"] = id_card.get("backObjectPath")
    if customer.selfie:
        ekyc_images["selfie"] = selfie.get("objectPath")
    return {
        "customerId": customer.id,
        "phone": customer.phone,
        "email": customer.email,
        "ocr": id_card.get("ocr"),
        "manualData": bool(id_card.get("manualData")),
        "faceScore": selfie.get("faceScore"),
        "ekycAttempts": len(attempts),
        "reviewFlags": customer.review_flags,
        "amlResult": customer.aml_result,
        "persona": customer.persona,
        "profile": customer.profile,
        "submittedAt": customer.submitted_at.isoformat() if customer.submitted_at else None,
        "documents": documents,
        "ekycImages": ekyc_images,
    }
