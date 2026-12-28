"""Turning banker rows into the workbench JSON shapes.

Document and eKYC-image links are short-lived signed URLs (ten minutes), the same mechanism the
customer file route verifies.
"""

from __future__ import annotations

from typing import Any

from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import audit
from lendflow.core.errors import ApiException
from lendflow.core.storage import get_object_store
from lendflow.domains.banker import applications as application_service
from lendflow.domains.banker import appraisals as appraisal_service
from lendflow.domains.banker import authority, credit_profile, kyc
from lendflow.domains.banker.schemas import (
    ApplicationDetail,
    ApplicationSummary,
    AppraisalView,
    AuditView,
    Customer360,
    CustomerProfile,
    DocumentReview,
    DocumentView,
    KycCaseDetail,
    KycCaseSummary,
    LoanDecision,
    Ocr,
    Offer,
    Quote,
    ScoreFactor,
)
from lendflow.models.appraisal import Appraisal
from lendflow.models.banker_application import BankerApplication
from lendflow.models.customer import Customer
from lendflow.models.decision_log import DecisionLog
from lendflow.models.kyc_case import KycCase

_URL_MINUTES = 10


async def _signed(object_path: str | None) -> str | None:
    if not object_path:
        return None
    return await get_object_store().presigned_url(object_path, _URL_MINUTES)


def _ocr(data: dict[str, Any] | None) -> Ocr | None:
    return Ocr.model_validate(data) if data else None


def _profile(data: dict[str, Any] | None) -> CustomerProfile | None:
    return CustomerProfile.model_validate(data) if data else None


def kyc_summary(case: KycCase) -> KycCaseSummary:
    full_name = (case.ocr or {}).get("fullName")
    return KycCaseSummary(
        id=case.id,
        customer_id=case.customer_id,
        full_name=full_name,
        phone=case.phone,
        priority=case.priority,
        status=case.status,
        review_flags=case.review_flags or [],
        aml_result=case.aml_result,
        face_score=case.face_score,
        info_request_rounds=case.info_request_rounds,
        submitted_at=case.submitted_at.isoformat(),
        sla_breached=kyc.sla_breached(case),
    )


async def _document_view(doc: dict[str, Any]) -> DocumentView:
    review = doc.get("review")
    scan = doc.get("scanStatus") or "CLEAN"
    url = await _signed(doc.get("objectPath")) if scan == "CLEAN" else None
    return DocumentView(
        id=str(doc.get("id") or ""),
        type=str(doc.get("type") or ""),
        file_name=str(doc.get("fileName") or ""),
        content_type=doc.get("contentType"),
        size=doc.get("size"),
        after_info_request=doc.get("afterInfoRequest"),
        url=url,
        scan_status=scan,
        uploaded_at=doc.get("uploadedAt"),
        review=DocumentReview.model_validate(review) if review else None,
    )


async def kyc_detail(case: KycCase) -> KycCaseDetail:
    documents = [await _document_view(doc) for doc in (case.documents or [])]
    image_urls: dict[str, str] = {}
    for key, path in (case.ekyc_images or {}).items():
        signed = await _signed(path)
        if signed is not None:
            image_urls[key] = signed
    return KycCaseDetail(
        summary=kyc_summary(case),
        ocr=_ocr(case.ocr),
        profile=_profile(case.profile),
        manual_data=case.manual_data,
        ekyc_attempts=case.ekyc_attempts,
        documents=documents,
        ekyc_image_urls=image_urls,
        decision=case.decision,
        kyc_level=case.kyc_level,
        assignee=case.assignee,
        persona=case.persona,
    )


async def _customer(session: AsyncSession, customer_id: str) -> Customer | None:
    return await session.get(Customer, customer_id)


async def application_summary(session: AsyncSession, app: BankerApplication) -> ApplicationSummary:
    customer = await _customer(session, app.customer_id)
    full_name = ((customer.id_card or {}).get("ocr") or {}).get("fullName") if customer else None
    appraisal = await appraisal_service.for_collateral(session, app.collateral_id)
    return ApplicationSummary(
        id=app.id,
        customer_id=app.customer_id,
        full_name=full_name,
        product=app.product,
        amount=app.amount,
        term_months=app.term_months,
        purpose=app.purpose,
        status=app.status,
        credit_score=app.credit_score,
        risk_grade=app.risk_grade,
        dti=app.dti,
        auto_outcome=app.auto_outcome,
        reason_codes=app.reason_codes or [],
        annual_rate=app.annual_rate,
        collateral_status=appraisal.status if appraisal else None,
        created_at=app.created_at.isoformat(),
        sla_breached=application_service.sla_breached(app),
    )


def _decision(data: dict[str, Any] | None) -> LoanDecision | None:
    if not data:
        return None
    return LoanDecision(
        decision=data.get("type", data.get("decision", "")),
        amount=data.get("amount", 0),
        term_months=data.get("termMonths", 0),
        annual_rate=data.get("rate", 0),
        fee=data.get("fee", 0),
        reason_code=data.get("reasonCode"),
        note=data.get("note"),
        decided_by=data.get("decidedBy"),
        authority_level=data.get("authorityLevel"),
        decided_at=data.get("decidedAt"),
    )


def _offer(data: dict[str, Any] | None) -> Offer | None:
    if not data:
        return None
    return Offer(
        amount=data["amount"],
        term_months=data["termMonths"],
        annual_rate=data.get("rate", 0),
        emi=data.get("emi", 0),
        expires_on=data.get("expiresOn", ""),
    )


async def appraisal_view(appraisal: Appraisal) -> AppraisalView:
    return AppraisalView(
        id=appraisal.id,
        collateral_id=appraisal.collateral_id,
        type=appraisal.type,
        description=appraisal.description,
        declared_value=appraisal.declared_value,
        manufacture_year=appraisal.manufacture_year,
        ownership=appraisal.ownership,
        status=appraisal.status,
        appraiser=appraisal.appraiser,
        value=appraisal.value,
        max_ltv=appraisal.max_ltv or appraisal_service.max_ltv(appraisal.type),
        max_amount=appraisal.max_amount,
        valid_until=appraisal.valid_until.isoformat() if appraisal.valid_until else None,
        note=appraisal.note,
        rejection_reason=appraisal.rejection_reason,
        created_on=appraisal.created_on.isoformat(),
        due_on=appraisal.due_on.isoformat(),
        appraised_at=appraisal.appraised_at.isoformat() if appraisal.appraised_at else None,
        documents=[await _document_view(doc) for doc in appraisal.documents or []],
        sla_breached=appraisal_service.late(appraisal),
    )


def _audit_view(row: DecisionLog) -> AuditView:
    return AuditView(
        at=row.created_at.isoformat(),
        actor=row.actor,
        role=row.role,
        action=row.action,
        from_status=row.from_status,
        to_status=row.to_status,
        reason=row.reason,
    )


async def customer_360(session: AsyncSession, customer_id: str) -> Customer360:
    customer = await _customer(session, customer_id)
    if customer is None:
        raise ApiException.not_found("Customer")
    cases = await kyc.for_customer(session, customer_id)
    applications = await application_service.for_customer(session, customer_id)
    appraisals = await appraisal_service.for_customer(session, customer_id)
    entities = [row.id for row in (*cases, *applications, *appraisals)]
    return Customer360(
        customer_id=customer_id,
        ocr=_ocr((customer.id_card or {}).get("ocr")),
        profile=_profile(customer.profile),
        credit_profile=await credit_profile.for_customer(session, customer),
        kyc_cases=[kyc_summary(case) for case in cases],
        applications=[await application_summary(session, app) for app in applications],
        appraisals=[await appraisal_view(row) for row in appraisals],
        audit_trail=[_audit_view(row) for row in await audit.trail(session, entities)],
    )


async def application_detail(session: AsyncSession, app: BankerApplication) -> ApplicationDetail:
    customer = await _customer(session, app.customer_id)
    ocr = (customer.id_card or {}).get("ocr") if customer else None
    profile = customer.profile if customer else None
    breakdown = [
        ScoreFactor(factor=row.get("code", ""), points=row.get("points", 0), note=row.get("note"))
        for row in (app.breakdown or [])
    ]
    appraisal = await appraisal_service.for_collateral(session, app.collateral_id)
    entities = [app.id] if appraisal is None else [app.id, appraisal.id]
    return ApplicationDetail(
        summary=await application_summary(session, app),
        quote=Quote.model_validate(app.quote) if app.quote else None,
        decision=_decision(app.decision),
        offer=_offer(app.offer),
        collateral=app.collateral,
        appraisal=await appraisal_view(appraisal) if appraisal else None,
        score_breakdown=breakdown,
        customer_profile=_profile(profile),
        ocr=_ocr(ocr),
        credit_profile=await credit_profile.for_customer(session, customer) if customer else None,
        audit_trail=[_audit_view(row) for row in await audit.trail(session, entities)],
        max_approvable_amount=appraisal.max_amount if appraisal else None,
        requires_escalation=app.risk_grade is not None
        and authority.requires_manager(app.amount, app.risk_grade),
    )
