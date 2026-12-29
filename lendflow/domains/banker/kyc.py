"""The onboarding queue and the KYC officer's decision (design sections 6.4 and 7.1, event 3).

Ported from the Java ``KycService``. A blacklist hit never reaches the queue: B refuses it on its
own and publishes ``customer.kyc_decided``.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import audit, businessdate
from lendflow.core.errors import ApiException
from lendflow.core.events import Correlation, publish
from lendflow.core.events import types as event_types
from lendflow.core.ids import next_id
from lendflow.core.security import Roles
from lendflow.domains.banker.enums import CaseStatus, DocReviewVerdict, Priority
from lendflow.models.kyc_case import KycCase

log = logging.getLogger(__name__)

MAX_INFO_REQUESTS = 2
NOTE_MAX = 500


def _priority_of(case: KycCase) -> str:
    if case.aml_result == "PEP":
        return Priority.RED
    needs_closer_look = case.manual_data or bool(case.review_flags)
    return Priority.YELLOW if needs_closer_look else Priority.GREEN


def _kyc_level_of(case: KycCase) -> str:
    full = not case.manual_data and case.face_score is not None and case.face_score >= 80
    return "FULL" if full else "BASIC"


async def intake(
    session: AsyncSession, customer_id: str, payload: dict[str, Any], resubmission: bool
) -> None:
    latest = (
        await session.exec(
            select(KycCase)
            .where(KycCase.customer_id == customer_id)
            .order_by(col(KycCase.submitted_at).desc())
        )
    ).first()
    case = (
        latest
        if latest is not None and (resubmission or latest.status != CaseStatus.DECIDED)
        else None
    )
    if case is None:
        case = KycCase(
            id=await next_id(session, "KYC"),
            customer_id=customer_id,
            submitted_at=datetime.now(UTC),
            submitted_on=businessdate.today(),
        )

    case.phone = payload.get("phone")
    case.email = payload.get("email")
    case.ocr = payload.get("ocr")
    case.profile = payload.get("profile")
    case.face_score = payload.get("faceScore")
    case.ekyc_attempts = payload.get("ekycAttempts", 0) or 0
    case.manual_data = bool(payload.get("manualData"))
    case.review_flags = payload.get("reviewFlags") or []
    case.aml_result = payload.get("amlResult") or "CLEAR"
    case.documents = payload.get("documents") or []
    case.ekyc_images = payload.get("ekycImages") or {}
    case.persona = payload.get("persona")
    case.submitted_at = datetime.now(UTC)
    case.submitted_on = businessdate.today()
    case.status = CaseStatus.PENDING
    case.priority = _priority_of(case)
    case.kyc_level = _kyc_level_of(case)
    session.add(case)

    if case.aml_result == "BLACKLIST":
        log.info("kyc auto-rejected on the AML blacklist customerId=%s", customer_id)
        await _apply_decision(
            session,
            case,
            {
                "decision": "REJECTED",
                "reasonCode": "AML_BLACKLIST",
                "note": "Automatic refusal: match on the AML blacklist",
                "decidedBy": "system",
                "decidedAt": datetime.now(UTC).isoformat(),
            },
        )


async def require(session: AsyncSession, case_id: str) -> KycCase:
    case = await session.get(KycCase, case_id)
    if case is None:
        raise ApiException.not_found("Case")
    return case


async def queue(session: AsyncSession, status: str | None, priority: str | None) -> list[KycCase]:
    wanted = status or CaseStatus.PENDING
    query = select(KycCase).where(KycCase.status == wanted)
    if priority:
        query = query.where(KycCase.priority == priority)
    rows = (await session.exec(query.order_by(col(KycCase.submitted_at)))).all()
    return list(rows)


async def for_customer(session: AsyncSession, customer_id: str) -> list[KycCase]:
    rows = (
        await session.exec(
            select(KycCase)
            .where(KycCase.customer_id == customer_id)
            .order_by(col(KycCase.submitted_at).desc())
        )
    ).all()
    return list(rows)


def _doc_clean(doc: dict[str, Any]) -> bool:
    return (doc.get("scanStatus") or "CLEAN") == "CLEAN"


def _doc_rejected(doc: dict[str, Any]) -> bool:
    return (doc.get("review") or {}).get("verdict") == DocReviewVerdict.REJECTED


async def review_document(
    session: AsyncSession,
    case_id: str,
    document_id: str,
    verdict: str | None,
    reason_code: str | None,
    note: str | None,
    actor: str,
) -> KycCase:
    case = await require(session, case_id)
    if case.status == CaseStatus.DECIDED:
        raise ApiException.invalid_transition(case.status)
    fields: dict[str, str] = {}
    if verdict not in (DocReviewVerdict.ACCEPTED, DocReviewVerdict.REJECTED):
        fields["verdict"] = "Accept the file or refuse it."
    if verdict == DocReviewVerdict.REJECTED and not reason_code:
        fields["reasonCode"] = "Choose why the file cannot be used."
    clean_note = (note or "").strip()
    if len(clean_note) > NOTE_MAX:
        fields["note"] = f"A note is at most {NOTE_MAX} characters."
    if fields:
        raise ApiException.validation(fields)

    documents = [dict(d) for d in case.documents]
    found = next((d for d in documents if d.get("id") == document_id), None)
    if found is None:
        raise ApiException.not_found("Document")
    found["review"] = {
        "verdict": verdict,
        "reasonCode": reason_code if verdict == DocReviewVerdict.REJECTED else None,
        "note": clean_note or None,
        "decidedBy": actor,
        "decidedAt": datetime.now(UTC).isoformat(),
    }
    case.documents = documents  # replace whole jsonb column
    session.add(case)
    await session.commit()
    return case


async def decide(
    session: AsyncSession,
    case_id: str,
    decision: str | None,
    reason_code: str | None,
    doc_types: list[str] | None,
    note: str | None,
    actor: str,
) -> KycCase:
    case = await require(session, case_id)
    if case.status == CaseStatus.DECIDED:
        raise ApiException.invalid_transition(case.status)
    files = case.documents or []
    refused = [d for d in files if _doc_rejected(d)]
    fields: dict[str, str] = {}
    requested: list[str] = []

    if decision == "VERIFIED":
        if refused:
            raise ApiException(
                409,
                "DOCUMENT_REFUSED",
                "A file on this case was refused. Ask for it again, or accept it first.",
                details={"documents": [d["id"] for d in refused]},
            )
        unclean = [d["id"] for d in files if not _doc_clean(d)]
        if unclean:
            raise ApiException(
                409,
                "DOCUMENT_NOT_CLEAN",
                "A file on this case did not pass the malware scan.",
                details={"documents": unclean},
            )
    elif decision == "REJECTED":
        if not reason_code:
            fields["reasonCode"] = "Choose a reason for the refusal."
    elif decision == "INFO_REQUESTED":
        if case.info_request_rounds >= MAX_INFO_REQUESTS:
            raise ApiException(
                409, "INFO_REQUEST_LIMIT", "More information can be requested at most 2 times."
            )
        if doc_types:
            requested = list(doc_types)
        elif refused:
            requested = list(dict.fromkeys(d["type"] for d in refused))
        else:
            fields["docTypes"] = "Choose at least one document, or refuse one that arrived."
        clean_note = (note or "").strip()
        if not 10 <= len(clean_note) <= NOTE_MAX:
            fields["note"] = f"Write a note of 10 to {NOTE_MAX} characters."
    else:
        fields["decision"] = "Choose Approve, Refuse or Request more information."
    if fields:
        raise ApiException.validation(fields)

    made = {
        "decision": decision,
        "reasonCode": reason_code,
        "requestedDocTypes": requested or None,
        "note": note,
        "decidedBy": actor,
        "decidedAt": datetime.now(UTC).isoformat(),
    }
    await _apply_decision(session, case, made)
    await session.commit()
    return case


async def _apply_decision(session: AsyncSession, case: KycCase, decision: dict[str, Any]) -> None:
    previous = case.status
    case.decision = decision
    case.decided_at = datetime.now(UTC)
    case.assignee = decision.get("decidedBy")
    if decision["decision"] == "INFO_REQUESTED":
        case.info_request_rounds += 1
        case.status = CaseStatus.INFO_REQUESTED
    else:
        case.status = CaseStatus.DECIDED
    session.add(case)
    actor = decision.get("decidedBy") or audit.SYSTEM
    audit.record(
        session,
        audit.KYC_CASE,
        case.id,
        decision["decision"],
        actor=actor,
        roles=None if actor == audit.SYSTEM else [Roles.KYC_OFFICER],
        from_status=previous,
        to_status=case.status,
        reason=decision.get("note") or decision.get("reasonCode"),
    )

    payload: dict[str, Any] = {
        "customerId": case.customer_id,
        "caseId": case.id,
        "decision": decision["decision"],
        "kycLevel": case.kyc_level,
        "amlResult": case.aml_result,
        "reasonCode": decision.get("reasonCode"),
        "requestedDocTypes": decision.get("requestedDocTypes"),
        "refusedDocuments": _refused_documents(case),
        "note": decision.get("note"),
        "decidedBy": decision.get("decidedBy"),
        "decidedAt": decision.get("decidedAt"),
        "priority": case.priority,
    }
    if decision["decision"] == "VERIFIED":
        payload["customerProfile"] = case.profile
        payload["ocr"] = case.ocr
    await publish(
        session,
        event_types.CUSTOMER_KYC_DECIDED,
        Correlation(customer_id=case.customer_id),
        payload,
    )
    log.info(
        "kyc decided caseId=%s customerId=%s decision=%s",
        case.id,
        case.customer_id,
        decision["decision"],
    )


def _refused_documents(case: KycCase) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for doc in case.documents or []:
        if not _doc_rejected(doc):
            continue
        review = doc.get("review") or {}
        out.append(
            {
                "id": doc.get("id"),
                "type": doc.get("type"),
                "fileName": doc.get("fileName"),
                "reasonCode": review.get("reasonCode"),
                "note": review.get("note"),
                "decidedBy": review.get("decidedBy"),
                "decidedAt": review.get("decidedAt"),
            }
        )
    return out


def sla_breached(case: KycCase) -> bool:
    from lendflow.core.dates import days_between

    return (
        case.status == CaseStatus.PENDING
        and days_between(case.submitted_on, businessdate.today()) > 1
    )
