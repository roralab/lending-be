"""Turns stored rows into the exact JSON the customer app expects.

Ported from the Java ``ViewMapper`` (the onboarding, eKYC and document parts; loan and contract
views arrive with later phases). The stored JSON blobs are already camelCase, so they validate
straight into the response models.
"""

from __future__ import annotations

from datetime import datetime

from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import businessdate, docreason
from lendflow.domains.customer import repo, rules
from lendflow.domains.customer.enums import CollateralStatus, OnboardingStatus
from lendflow.domains.customer.schemas import (
    CollateralView,
    DocumentItem,
    DocumentReview,
    EkycView,
    IdCardView,
    LoanApplicationView,
    OnboardingView,
    SelfieView,
)
from lendflow.models.collateral import Collateral
from lendflow.models.customer import Customer
from lendflow.models.document import DocumentRecord
from lendflow.models.loan import LoanRequest


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment is not None else None


def _review(record: DocumentRecord) -> DocumentReview | None:
    if record.review_verdict is None:
        return None
    return DocumentReview(
        verdict=record.review_verdict,
        reason_code=record.review_reason,
        reason=docreason.text_for(record.review_reason),
        note=record.review_note,
        reviewed_at=_iso(record.reviewed_at),
    )


def document_view(record: DocumentRecord) -> DocumentItem:
    return DocumentItem(
        id=record.id,
        type=record.type,
        file_name=record.file_name,
        size=record.size,
        content_type=record.content_type,
        uploaded_at=_iso(record.uploaded_at) or "",
        after_info_request=record.after_info_request,
        scan_status=record.scan_status,
        review=_review(record),
    )


def ekyc_view(customer: Customer) -> EkycView:
    id_card = IdCardView.model_validate(customer.id_card) if customer.id_card else None
    selfie = SelfieView.model_validate(customer.selfie) if customer.selfie else None
    failures_today = customer.face_failures_on(businessdate.today())
    locked = (
        customer.locked_until.isoformat()
        if customer.status == OnboardingStatus.EKYC_LOCKED and customer.locked_until
        else None
    )
    return EkycView(
        id_card=id_card,
        selfie=selfie,
        ocr_failures=customer.ocr_failures,
        can_enter_manually=customer.ocr_failures >= rules.OCR_FAILURES_BEFORE_MANUAL,
        face_attempts_left_today=max(0, rules.MAX_FACE_FAILURES_PER_DAY - failures_today),
        locked_until=locked,
        review_flags=customer.review_flags or [],
    )


async def onboarding_view(session: AsyncSession, customer: Customer) -> OnboardingView:
    files = [
        document_view(record) for record in await repo.onboarding_documents(session, customer.id)
    ]
    required = [str(doc) for doc in rules.required_onboarding_docs(customer.profile)]
    return OnboardingView(
        status=customer.status,
        ekyc=ekyc_view(customer),
        profile=customer.profile,
        documents=files,
        required_doc_types=required,
        info_request=customer.info_request,
        rejection=customer.rejection,
        submitted_at=_iso(customer.submitted_at),
        verified_at=_iso(customer.verified_at),
        syncing=customer.syncing,
    )


async def collateral_view(session: AsyncSession, collateral: Collateral) -> CollateralView:
    docs = [
        document_view(record) for record in await repo.collateral_documents(session, collateral.id)
    ]
    return CollateralView(
        id=collateral.id,
        type=collateral.type,
        description=collateral.description,
        estimated_value=collateral.estimated_value,
        ownership=collateral.ownership,
        manufacture_year=collateral.manufacture_year,
        status=collateral.status,
        documents=docs,
        appraisal=collateral.appraisal,
        rejection_reason=collateral.rejection_reason,
        pledge=collateral.pledge,
        released_at=collateral.released_at.isoformat() if collateral.released_at else None,
    )


async def application_view(session: AsyncSession, request: LoanRequest) -> LoanApplicationView:
    collateral = None
    if request.collateral_id:
        row = await session.get(Collateral, request.collateral_id)
        if row is not None:
            collateral = await collateral_view(session, row)
    syncing = request.syncing or (
        collateral is not None
        and collateral.status in (CollateralStatus.DECLARED, CollateralStatus.UNDER_APPRAISAL)
    )
    return LoanApplicationView(
        id=request.id,
        product=request.product,
        amount=request.amount,
        term_months=request.term_months,
        purpose=request.purpose,
        status=request.status,
        created_at=request.created_at.isoformat(),
        updated_at=request.updated_at.isoformat(),
        quote=request.quote,
        assessment=request.assessment,
        decision=request.decision,
        offer=request.offer,
        collateral=collateral,
        contract_no=request.contract_no,
        history=request.history,
        syncing=syncing,
    )
