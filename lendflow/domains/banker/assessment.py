"""Assessment and automatic credit decisions (design sections 6.6, 6.7, 7.2; events 5 and 6).

Ported from the Java banker ``ApplicationService`` (the automatic path). The outcome is worked out
the moment ``loan.requested`` arrives; ``loan.assessed`` and, for the automatic outcomes,
``loan.decided`` are published back. Manual review is left for a human; secured loans always land
there, together with a job for the appraiser.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import audit, businessdate, money
from lendflow.core.events import Correlation, publish
from lendflow.core.events import types as event_types
from lendflow.domains.banker import appraisals, decision, pricing, scoring
from lendflow.domains.banker.enums import AutoOutcome
from lendflow.domains.loan.enums import ContractStatus
from lendflow.models.banker_application import BankerApplication
from lendflow.models.contract import Contract

log = logging.getLogger(__name__)


async def intake(
    session: AsyncSession, customer_id: str, application_id: str, payload: dict[str, Any]
) -> None:
    if await session.get(BankerApplication, application_id) is not None:
        return
    collateral = payload.get("collateral")
    requested_on = (
        date.fromisoformat(payload["requestedOn"])
        if payload.get("requestedOn")
        else businessdate.today()
    )
    application = BankerApplication(
        id=application_id,
        customer_id=customer_id,
        product=payload["product"],
        amount=payload["amount"],
        term_months=payload["termMonths"],
        purpose=payload.get("purpose", ""),
        monthly_income=payload.get("monthlyIncome", 0) or 0,
        existing_monthly_debt=payload.get("existingMonthlyDebt", 0) or 0,
        employment_type=payload.get("employmentType"),
        persona=payload.get("persona"),
        quote=payload.get("quote"),
        collateral=collateral,
        collateral_id=collateral.get("collateralId") if collateral else None,
        requested_on=requested_on,
        created_at=datetime.now(UTC),
    )
    session.add(application)
    await _assess(session, application)


async def _has_overdue_loan(session: AsyncSession, customer_id: str) -> bool:
    overdue = await session.exec(
        select(Contract.contract_no)
        .where(Contract.customer_id == customer_id)
        .where(Contract.status == ContractStatus.OVERDUE)
        .limit(1)
    )
    return overdue.first() is not None


async def _assess(session: AsyncSession, application: BankerApplication) -> None:
    result = scoring.score(application, None)
    grade = pricing.grade_of(result.score)
    rate = pricing.rate_for(application.product, grade)
    instalment = (
        0 if rate is None else pricing.instalment(application.amount, rate, application.term_months)
    )
    dti = pricing.dti(application.existing_monthly_debt, instalment, application.monthly_income)

    application.credit_score = result.score
    application.risk_grade = grade.value
    application.annual_rate = rate
    application.dti = dti
    application.breakdown = result.breakdown

    outcome = decision.decide(
        application.product,
        application.amount,
        grade,
        dti,
        has_overdue=await _has_overdue_loan(session, application.customer_id),
    )
    application.auto_outcome = outcome.outcome.value
    application.reason_codes = outcome.reason_codes
    session.add(application)

    opens_appraisal = (
        outcome.outcome == AutoOutcome.MANUAL_REVIEW and application.collateral is not None
    )
    await publish(
        session,
        event_types.LOAN_ASSESSED,
        Correlation(customer_id=application.customer_id, application_id=application.id),
        {
            "applicationId": application.id,
            "creditScore": application.credit_score,
            "riskGrade": grade.value,
            "dti": dti,
            "outcome": outcome.outcome.value,
            "reasonCodes": outcome.reason_codes,
            "annualRate": None if rate is None else pricing.rate_for_event(rate),
            "assessedOn": businessdate.today().isoformat(),
            "collateralId": application.collateral_id,
            "collateralStatus": "UNDER_APPRAISAL" if opens_appraisal else None,
        },
    )
    log.info(
        "application assessed applicationId=%s score=%d grade=%s dti=%s outcome=%s",
        application.id,
        application.credit_score,
        grade.value,
        dti,
        outcome.outcome.value,
    )

    audit.record(
        session,
        audit.APPLICATION,
        application.id,
        "ASSESSED",
        from_status=application.status,
        to_status=outcome.outcome.value,
        reason=", ".join(outcome.reason_codes),
    )

    if outcome.outcome == AutoOutcome.AUTO_REJECTED:
        await _reject(session, application, outcome.reason_codes[0], "Automatic decision")
    elif outcome.outcome == AutoOutcome.AUTO_APPROVED:
        await _approve(
            session,
            application,
            application.amount,
            application.term_months,
            rate,
            "system",
            "SYSTEM",
        )
    else:
        application.status = "MANUAL_REVIEW"
        session.add(application)
        await appraisals.open_job(session, application)


async def _approve(
    session: AsyncSession,
    application: BankerApplication,
    amount: int,
    term_months: int,
    rate: float | None,
    decided_by: str,
    level: str,
) -> None:
    rate = rate or 0.0
    fee = money.disbursement_fee(amount)
    application.amount = amount
    application.term_months = term_months
    application.annual_rate = rate
    application.decision = {
        "type": "APPROVED",
        "amount": amount,
        "termMonths": term_months,
        "rate": rate,
        "fee": fee,
        "decidedBy": decided_by,
        "authorityLevel": level,
        "decidedAt": datetime.now(UTC).isoformat(),
    }
    application.status = "APPROVED"
    session.add(application)
    await publish(
        session,
        event_types.LOAN_DECIDED,
        Correlation(customer_id=application.customer_id, application_id=application.id),
        _decided_payload(
            application, "APPROVED", amount, term_months, rate, None, decided_by, level
        ),
    )
    audit.record(
        session,
        audit.APPLICATION,
        application.id,
        "APPROVED",
        to_status=application.status,
        reason="Automatic approval",
    )
    log.info(
        "application approved applicationId=%s amount=%d rate=%s", application.id, amount, rate
    )


async def _reject(
    session: AsyncSession, application: BankerApplication, reason_code: str, note: str
) -> None:
    application.decision = {
        "type": "REJECTED",
        "amount": application.amount,
        "termMonths": application.term_months,
        "rate": application.annual_rate or 0,
        "fee": 0,
        "reasonCode": reason_code,
        "note": note,
        "decidedBy": "system",
        "authorityLevel": "SYSTEM",
        "decidedAt": datetime.now(UTC).isoformat(),
    }
    application.status = "REJECTED"
    session.add(application)
    await publish(
        session,
        event_types.LOAN_DECIDED,
        Correlation(customer_id=application.customer_id, application_id=application.id),
        _decided_payload(
            application,
            "REJECTED",
            application.amount,
            application.term_months,
            application.annual_rate,
            reason_code,
            "system",
            "SYSTEM",
        ),
    )
    audit.record(
        session,
        audit.APPLICATION,
        application.id,
        "REJECTED",
        to_status=application.status,
        reason=f"{note}: {reason_code}",
    )


def _decided_payload(
    application: BankerApplication,
    decision_type: str,
    amount: int,
    term_months: int,
    rate: float | None,
    reason_code: str | None,
    decided_by: str,
    level: str,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "applicationId": application.id,
        "decision": decision_type,
        "approvedAmount": amount,
        "termMonths": term_months,
        "annualRate": 0 if rate is None else pricing.rate_for_event(rate),
        "disbursementFee": money.disbursement_fee(amount) if decision_type == "APPROVED" else 0,
        "riskGrade": application.risk_grade,
        "creditScore": application.credit_score,
        "approvedBy": decided_by,
        "authorityLevel": level,
        "reasonCode": reason_code,
        "product": application.product,
        "collateralId": application.collateral_id,
        "decidedAt": now.isoformat(),
        "decidedOn": businessdate.today().isoformat(),
    }


async def withdrawn(session: AsyncSession, application_id: str) -> None:
    application = await session.get(BankerApplication, application_id)
    if application is None or application.status == "APPROVED":
        return
    previous = application.status
    application.status = "WITHDRAWN"
    session.add(application)
    await appraisals.cancel_for(session, application)
    audit.record(
        session,
        audit.APPLICATION,
        application.id,
        "WITHDRAWN",
        from_status=previous,
        to_status=application.status,
        reason="Withdrawn by the customer",
    )
