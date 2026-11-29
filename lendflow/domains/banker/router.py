"""HTTP routes of the banker workbench (app B).

Staff sign-in, the KYC queue and decisions, and the credit queue and decisions. Appraisals and
customer-360 are not included in this phase. Paths and shapes match ``apps/banker-web/src/api``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlmodel import col, func, select

from lendflow.core import businessdate
from lendflow.core.config import get_settings
from lendflow.core.db import SessionDep
from lendflow.core.security import Principal, Roles, require_roles
from lendflow.domains.banker import applications, kyc, staff, views
from lendflow.domains.banker.schemas import (
    ApplicationDetail,
    ApplicationSummary,
    DocumentReviewRequest,
    EscalateRequest,
    KycCaseDetail,
    KycCaseSummary,
    KycDecisionRequest,
    LoanDecisionRequest,
)
from lendflow.domains.customer.schemas import TokenRequest, TokenResponse
from lendflow.models.outbox import OutboxEntry

router = APIRouter(tags=["banker"])

KycOfficer = Annotated[Principal, Depends(require_roles(Roles.KYC_OFFICER, Roles.ADMIN))]
CreditOfficer = Annotated[
    Principal, Depends(require_roles(Roles.CREDIT_OFFICER, Roles.CREDIT_MANAGER, Roles.ADMIN))
]


@router.post("/api/staff/token")
async def staff_token(body: TokenRequest) -> TokenResponse:
    return staff.token(body)


@router.get("/api/health")
async def health(session: SessionDep) -> dict:
    pending = await session.exec(
        select(func.count()).select_from(OutboxEntry).where(col(OutboxEntry.published_at).is_(None))
    )
    return {
        "status": "ok",
        "service": get_settings().service_name,
        "businessDate": businessdate.today().isoformat(),
        "pendingOutboxEvents": int(pending.one()),
        "checks": {},
    }


# ---------------- KYC ----------------


@router.get("/api/kyc-cases")
async def kyc_queue(
    session: SessionDep,
    _: KycOfficer,
    status: str | None = None,
    priority: str | None = None,
) -> list[KycCaseSummary]:
    return [views.kyc_summary(case) for case in await kyc.queue(session, status, priority)]


@router.get("/api/kyc-cases/{case_id}")
async def kyc_case(case_id: str, session: SessionDep, _: KycOfficer) -> KycCaseDetail:
    return await views.kyc_detail(await kyc.require(session, case_id))


@router.post("/api/kyc-cases/{case_id}/decision")
async def decide_kyc(
    case_id: str, body: KycDecisionRequest, session: SessionDep, officer: KycOfficer
) -> KycCaseDetail:
    case = await kyc.decide(
        session,
        case_id,
        body.decision,
        body.reason_code,
        body.doc_types,
        body.note,
        officer.subject,
    )
    return await views.kyc_detail(case)


@router.post("/api/kyc-cases/{case_id}/documents/{document_id}/review")
async def review_document(
    case_id: str,
    document_id: str,
    body: DocumentReviewRequest,
    session: SessionDep,
    officer: KycOfficer,
) -> KycCaseDetail:
    case = await kyc.review_document(
        session, case_id, document_id, body.verdict, body.reason_code, body.note, officer.subject
    )
    return await views.kyc_detail(case)


# ---------------- credit applications ----------------


@router.get("/api/applications")
async def application_queue(
    session: SessionDep, _: CreditOfficer, queue: str = "review"
) -> list[ApplicationSummary]:
    rows = await applications.queue(session, queue)
    return [await views.application_summary(session, app) for app in rows]


@router.get("/api/applications/{application_id}")
async def application(
    application_id: str, session: SessionDep, _: CreditOfficer
) -> ApplicationDetail:
    return await views.application_detail(
        session, await applications.require(session, application_id)
    )


@router.post("/api/applications/{application_id}/decision")
async def decide_application(
    application_id: str, body: LoanDecisionRequest, session: SessionDep, officer: CreditOfficer
) -> ApplicationDetail:
    app = await applications.decide(
        session,
        application_id,
        decision=body.decision,
        amount=body.amount,
        term_months=body.term_months,
        reason_code=body.reason_code,
        note=body.note,
        actor=officer.subject,
        roles=officer.roles,
    )
    return await views.application_detail(session, app)


@router.post("/api/applications/{application_id}/escalate")
async def escalate_application(
    application_id: str, body: EscalateRequest, session: SessionDep, officer: CreditOfficer
) -> ApplicationDetail:
    app = await applications.escalate(session, application_id, body.note, officer.subject)
    return await views.application_detail(session, app)


@router.post("/api/applications/{application_id}/override")
async def override_application(
    application_id: str, body: EscalateRequest, session: SessionDep, officer: CreditOfficer
) -> ApplicationDetail:
    app = await applications.override(
        session, application_id, body.note, officer.subject, officer.roles
    )
    return await views.application_detail(session, app)
