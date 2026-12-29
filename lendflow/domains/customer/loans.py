"""Quotes, loan requests, offer answers and withdrawals (design sections 6.5 and 6.10).

Ported from the Java ``LoanService``. The decision belongs to B: a request is validated here, then
published as ``loan.requested`` and assessed by the in-process banker credit engine, which answers
with ``loan.assessed`` and ``loan.decided``. Those events are applied back in ``events.py``.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import businessdate
from lendflow.core.errors import ApiException
from lendflow.core.events import Correlation, publish
from lendflow.core.events import types as event_types
from lendflow.core.formatting import vnd
from lendflow.core.ids import next_id
from lendflow.core.messages import msg
from lendflow.domains.banker import quote as banker_quote
from lendflow.domains.customer import drafts, repo, rules, views
from lendflow.domains.customer.enums import (
    ApplicationStatus,
    CollateralType,
    OnboardingStatus,
    Ownership,
    Product,
)
from lendflow.domains.customer.schemas import (
    CollateralInput,
    LoanApplicationView,
    LoanRequestInput,
    Quote,
    QuoteRequest,
)
from lendflow.domains.loan.enums import ContractStatus
from lendflow.models.collateral import Collateral
from lendflow.models.contract import Contract
from lendflow.models.customer import Customer
from lendflow.models.loan import LoanRequest

log = logging.getLogger(__name__)

_IN_PROGRESS = (
    ApplicationStatus.SUBMITTED,
    ApplicationStatus.MANUAL_REVIEW,
    ApplicationStatus.ESCALATED,
    ApplicationStatus.COUNTER_OFFERED,
)

_RUNNING = (
    ContractStatus.PENDING_SIGNATURE,
    ContractStatus.SIGNED,
    ContractStatus.PENDING_DISBURSEMENT,
    ContractStatus.ACTIVE,
    ContractStatus.OVERDUE,
)


def _income(customer: Customer) -> int:
    return (customer.profile or {}).get("monthlyIncome", 0) or 0


def _debt(customer: Customer) -> int:
    return (customer.profile or {}).get("existingMonthlyDebt", 0) or 0


def _price(customer: Customer, product: Product, amount: int, term_months: int) -> dict[str, Any]:
    return banker_quote.quote(product, amount, term_months, _income(customer), customer.persona)


def quote(customer: Customer, request: QuoteRequest) -> Quote:
    product = request.product
    if product is None:
        raise ApiException(
            422, "VALIDATION", msg("PRODUCT_REQUIRED"), fields={"product": msg("PRODUCT_REQUIRED")}
        )
    fields: dict[str, str] = {}
    if (error := rules.validate_amount(product, request.amount)) is not None:
        fields["amount"] = error
    if (
        error := rules.validate_term(product, request.term_months, request.collateral_type)
    ) is not None:
        fields["termMonths"] = error
    if fields:
        raise ApiException.validation(fields)
    priced = _price(customer, product, request.amount or 0, request.term_months or 0)
    return Quote.model_validate(priced)


async def list_applications(session: AsyncSession, customer: Customer) -> list[LoanApplicationView]:
    rows = (
        await session.exec(
            select(LoanRequest)
            .where(LoanRequest.customer_id == customer.id)
            .order_by(col(LoanRequest.created_at).desc())
        )
    ).all()
    return [await views.application_view(session, row) for row in rows]


async def _require(session: AsyncSession, customer: Customer, application_id: str) -> LoanRequest:
    request = await session.get(LoanRequest, application_id)
    if request is None or request.customer_id != customer.id:
        raise ApiException.not_found("Application")
    return request


async def get(
    session: AsyncSession, customer: Customer, application_id: str
) -> LoanApplicationView:
    return await views.application_view(session, await _require(session, customer, application_id))


async def create(
    session: AsyncSession, customer: Customer, input_: LoanRequestInput
) -> LoanApplicationView:
    product, amount, term_months, purpose = await _validate(session, customer, input_)
    application_id = await next_id(session, "APP")
    collateral_id = None
    if product == Product.SL and input_.collateral is not None:
        collateral_id = await _create_collateral(
            session, customer, application_id, input_.collateral
        )

    now = datetime.now(UTC)
    request = LoanRequest(
        id=application_id,
        customer_id=customer.id,
        product=product,
        amount=amount,
        term_months=term_months,
        purpose=purpose,
        quote=_price(customer, product, amount, term_months),
        collateral_id=collateral_id,
        syncing=True,
        created_at=now,
        updated_at=now,
    )
    request.move_to(ApplicationStatus.SUBMITTED, None)
    session.add(request)
    await publish(
        session,
        event_types.LOAN_REQUESTED,
        Correlation(customer_id=customer.id, application_id=application_id),
        await _requested_payload(session, customer, request),
    )
    # The loan has been sent, so there is nothing left to come back to.
    await drafts.discard(session, customer, product)
    await session.commit()
    log.info(
        "loan requested applicationId=%s product=%s amount=%d", application_id, product, amount
    )
    return await views.application_view(session, request)


async def respond_to_offer(
    session: AsyncSession, customer: Customer, application_id: str, accept: bool
) -> LoanApplicationView:
    request = await _require(session, customer, application_id)
    if request.status != ApplicationStatus.COUNTER_OFFERED or request.offer is None:
        raise ApiException.conflict("INVALID_TRANSITION")
    from datetime import date

    if date.fromisoformat(request.offer["expiresOn"]) < businessdate.today():
        raise ApiException.conflict("OFFER_EXPIRED")
    request.syncing = True
    session.add(request)
    await publish(
        session,
        event_types.LOAN_OFFER_RESPONDED,
        Correlation(customer_id=customer.id, application_id=application_id),
        {
            "accepted": accept,
            "offerAmount": request.offer["amount"],
            "offerTermMonths": request.offer["termMonths"],
            "respondedOn": businessdate.today().isoformat(),
        },
    )
    await session.commit()
    return await views.application_view(session, request)


async def withdraw(
    session: AsyncSession, customer: Customer, application_id: str
) -> LoanApplicationView:
    request = await _require(session, customer, application_id)
    if request.status not in (
        ApplicationStatus.SUBMITTED,
        ApplicationStatus.MANUAL_REVIEW,
        ApplicationStatus.ESCALATED,
    ):
        raise ApiException.conflict("WITHDRAW_NOT_ALLOWED")
    request.move_to(ApplicationStatus.WITHDRAWN, "Withdrawn by customer")
    request.syncing = False
    session.add(request)
    await publish(
        session,
        event_types.LOAN_WITHDRAWN,
        Correlation(customer_id=customer.id, application_id=application_id),
        {"withdrawnOn": businessdate.today().isoformat()},
    )
    await session.commit()
    return await views.application_view(session, request)


async def _create_collateral(
    session: AsyncSession, customer: Customer, application_id: str, input_: CollateralInput
) -> str:
    collateral = Collateral(
        id=await next_id(session, "COL"),
        customer_id=customer.id,
        application_id=application_id,
        type=input_.type or CollateralType.PROPERTY,
        description=(input_.description or "").strip(),
        estimated_value=input_.estimated_value or 0,
        ownership=input_.ownership or Ownership.SOLE,
        manufacture_year=input_.manufacture_year if input_.type == CollateralType.CAR else None,
    )
    session.add(collateral)
    document_ids = set(input_.document_ids or [])
    for document in await repo.onboarding_documents(session, customer.id):
        if document.id in document_ids:
            document.collateral_id = collateral.id
            session.add(document)
    # Documents may already carry the DRAFT scope; reattach those too.
    for document in await repo.collateral_documents(session, "DRAFT"):
        if document.customer_id == customer.id and document.id in document_ids:
            document.collateral_id = collateral.id
            session.add(document)
    return collateral.id


async def _requested_payload(
    session: AsyncSession, customer: Customer, request: LoanRequest
) -> dict[str, Any]:
    profile = customer.profile or {}
    payload: dict[str, Any] = {
        "applicationId": request.id,
        "product": request.product,
        "amount": request.amount,
        "termMonths": request.term_months,
        "purpose": request.purpose,
        "monthlyIncome": profile.get("monthlyIncome", 0) or 0,
        "existingMonthlyDebt": profile.get("existingMonthlyDebt", 0) or 0,
        "employmentType": profile.get("employmentType"),
        "persona": customer.persona,
        "quote": request.quote,
        "requestedOn": businessdate.today().isoformat(),
    }
    if request.collateral_id is not None:
        collateral = await session.get(Collateral, request.collateral_id)
        if collateral is not None:
            documents = await repo.collateral_documents(session, collateral.id)
            payload["collateral"] = {
                "collateralId": collateral.id,
                "type": collateral.type,
                "description": collateral.description,
                "estimatedValue": collateral.estimated_value,
                "ownership": collateral.ownership,
                "manufactureYear": collateral.manufacture_year,
                "documents": [
                    {
                        "id": d.id,
                        "type": d.type,
                        "objectPath": d.object_path,
                        "fileName": d.file_name,
                        "contentType": d.content_type,
                        "size": d.size,
                        "uploadedAt": d.uploaded_at.isoformat(),
                    }
                    for d in documents
                ],
            }
    return payload


async def _validate(
    session: AsyncSession, customer: Customer, input_: LoanRequestInput
) -> tuple[Product, int, int, str]:
    """Everything A checks before a request may reach B (design sections 6.5 and 6.10)."""
    if customer.status != OnboardingStatus.VERIFIED:
        raise ApiException.conflict("NOT_VERIFIED")
    in_progress = (
        await session.exec(
            select(LoanRequest)
            .where(LoanRequest.customer_id == customer.id)
            .where(col(LoanRequest.status).in_([s.value for s in _IN_PROGRESS]))
        )
    ).first()
    if in_progress is not None:
        raise ApiException.conflict("APPLICATION_IN_PROGRESS")
    if await _running_loans(session, customer) >= rules.MAX_ACTIVE_LOANS:
        raise ApiException.conflict("ACTIVE_LOAN_LIMIT")

    product = input_.product
    if product is None:
        raise ApiException(
            422, "VALIDATION", msg("PRODUCT_REQUIRED"), fields={"product": msg("PRODUCT_REQUIRED")}
        )
    employment = (customer.profile or {}).get("employmentType")
    eligibility = rules.product_eligibility(product, employment, _income(customer))
    if eligibility is not None:
        code = "INCOME_TOO_LOW" if product == Product.PL else "SA_SALARIED_ONLY"
        raise ApiException(422, code, eligibility, fields={"product": eligibility})

    fields: dict[str, str] = {}
    amount_error = rules.validate_amount(product, input_.amount)
    if amount_error is not None:
        fields["amount"] = amount_error
    if amount_error is None and product == Product.SA:
        maximum = _income(customer) * rules.SA_MAX_SALARY_MONTHS
        if (input_.amount or 0) > maximum:
            fields["amount"] = msg("SA_MAX_SALARY", max=vnd(maximum))

    collateral = input_.collateral
    collateral_type = collateral.type if collateral is not None else None
    term_error = rules.validate_term(
        product, input_.term_months, collateral_type if product == Product.SL else None
    )
    if term_error is not None:
        fields["termMonths"] = term_error
    if input_.purpose is None or input_.purpose not in rules.LOAN_PURPOSES:
        fields["purpose"] = msg("PURPOSE_REQUIRED")
    if product == Product.SL:
        await _validate_collateral(session, customer, collateral, fields)
    if fields:
        raise ApiException.validation(fields)
    return product, input_.amount or 0, input_.term_months or 0, input_.purpose or ""


async def _running_loans(session: AsyncSession, customer: Customer) -> int:
    """Loans the customer has or is about to have (R-PRD-7)."""
    contracts = await session.exec(
        select(func.count())
        .select_from(Contract)
        .where(Contract.customer_id == customer.id)
        .where(col(Contract.status).in_([s.value for s in _RUNNING]))
    )
    # Approved a moment ago: its contract is still being drawn up.
    approved = await session.exec(
        select(func.count())
        .select_from(LoanRequest)
        .where(LoanRequest.customer_id == customer.id)
        .where(LoanRequest.status == ApplicationStatus.APPROVED)
        .where(col(LoanRequest.contract_no).is_(None))
    )
    return int(contracts.one()) + int(approved.one())


async def _validate_collateral(
    session: AsyncSession,
    customer: Customer,
    collateral: CollateralInput | None,
    fields: dict[str, str],
) -> None:
    if collateral is None or collateral.type is None:
        fields["collateral.type"] = msg("COLLATERAL_TYPE_REQUIRED")
        return
    description = (collateral.description or "").strip()
    if not 10 <= len(description) <= 255:
        fields["collateral.description"] = msg("COLLATERAL_DESCRIPTION_INVALID")
    if collateral.estimated_value is None or collateral.estimated_value <= 0:
        fields["collateral.estimatedValue"] = msg("COLLATERAL_VALUE_REQUIRED")
    if collateral.type == CollateralType.CAR:
        this_year = businessdate.today().year
        year = collateral.manufacture_year
        if year is None or year < 1980 or year > this_year:
            fields["collateral.manufactureYear"] = msg("COLLATERAL_YEAR_INVALID")
        elif rules.car_too_old(year, this_year):
            fields["collateral.manufactureYear"] = msg("COLLATERAL_CAR_TOO_OLD")
    if collateral.ownership is None:
        fields["collateral.ownership"] = msg("COLLATERAL_OWNERSHIP_REQUIRED")

    document_ids = set(collateral.document_ids or [])
    uploaded = {
        d.type
        for d in await repo.onboarding_documents(session, customer.id)
        if d.id in document_ids
    }
    uploaded |= {
        d.type
        for d in await repo.collateral_documents(session, "DRAFT")
        if d.customer_id == customer.id and d.id in document_ids
    }
    needed = list(rules.COLLATERAL[collateral.type].documents)
    if collateral.ownership == Ownership.JOINT_SPOUSE:
        needed.append("SPOUSE_CONSENT")
    from lendflow.domains.customer.enums import DocType

    for doc_type in needed:
        if doc_type not in uploaded:
            label = DocType(doc_type).label_in_sentence()
            fields[f"collateral.docs.{doc_type}"] = msg("COLLATERAL_DOC_REQUIRED", doc=label)
