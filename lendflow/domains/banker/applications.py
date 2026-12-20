"""Credit decisions a human makes on the cases the table sent to manual review.

Design sections 6.6, 6.7, 7.2 (event 6). Ported from the Java ``ApplicationService`` manual paths.
A decision publishes ``loan.decided``; the customer domain applies it, and an approval draws up the
contract (Phase 4). Secured-loan appraisal/LTV checks arrive with the appraisal work.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import businessdate, money
from lendflow.core.errors import ApiException
from lendflow.core.events import Correlation, publish
from lendflow.core.events import types as event_types
from lendflow.domains.banker import authority, pricing
from lendflow.domains.banker.enums import ApplicationStatus, AutoOutcome
from lendflow.models.banker_application import BankerApplication
from lendflow.models.kyc_case import KycCase

log = logging.getLogger(__name__)

OFFER_VALID_DAYS = 7

_QUEUES: dict[str, tuple[str, ...]] = {
    "review": (ApplicationStatus.MANUAL_REVIEW,),
    "escalated": (ApplicationStatus.ESCALATED,),
    "open": (
        ApplicationStatus.MANUAL_REVIEW,
        ApplicationStatus.ESCALATED,
        ApplicationStatus.COUNTER_OFFERED,
    ),
    "all": tuple(ApplicationStatus),
}


async def require(session: AsyncSession, application_id: str) -> BankerApplication:
    app = await session.get(BankerApplication, application_id)
    if app is None:
        raise ApiException.not_found("Application")
    return app


async def queue(session: AsyncSession, name: str) -> list[BankerApplication]:
    statuses = _QUEUES.get(name or "review")
    if statuses is None:
        raise ApiException(422, "VALIDATION", f"Unknown queue {name}")
    rows = (
        await session.exec(
            select(BankerApplication)
            .where(col(BankerApplication.status).in_(list(statuses)))
            .order_by(col(BankerApplication.created_at))
        )
    ).all()
    return list(rows)


async def decide(
    session: AsyncSession,
    application_id: str,
    *,
    decision: str | None,
    amount: int | None,
    term_months: int | None,
    reason_code: str | None,
    note: str | None,
    actor: str,
    roles: list[str],
) -> BankerApplication:
    app = await require(session, application_id)
    if app.status not in (ApplicationStatus.MANUAL_REVIEW, ApplicationStatus.ESCALATED):
        raise ApiException.invalid_transition(app.status)
    if app.status == ApplicationStatus.ESCALATED and not authority.may_act_on_escalated(roles):
        raise ApiException(
            409,
            "AUTHORITY_EXCEEDED",
            "This application was escalated. A credit manager has to decide it.",
        )
    # Every decision is measured against the amount on file, never the one in the request: above
    # the limit an officer may only escalate, whatever the answer would have been.
    if not authority.can_decide(roles, app.amount, app.risk_grade):
        raise ApiException(
            409,
            "AUTHORITY_EXCEEDED",
            "This amount or risk grade is above your approval limit. Escalate instead.",
            details={"officerLimit": authority.OFFICER_LIMIT, "riskGrade": app.risk_grade},
        )
    await _require_different_officer_than_kyc(session, app, actor)

    if decision == "APPROVED":
        await _approve(
            session,
            app,
            app.amount,
            app.term_months,
            app.annual_rate,
            actor,
            authority.level_of(roles),
        )
    elif decision == "REJECTED":
        if not reason_code:
            raise ApiException.validation({"reasonCode": "Choose a reason for the refusal."})
        await _reject(session, app, reason_code, note, actor, authority.level_of(roles))
    elif decision == "COUNTER_OFFERED":
        await _counter_offer(
            session,
            app,
            amount if amount is not None else app.amount,
            term_months or app.term_months,
            actor,
            roles,
        )
    else:
        raise ApiException.validation(
            {"decision": "Choose Approve, Refuse or Offer different terms."}
        )
    await session.commit()
    return app


async def escalate(
    session: AsyncSession, application_id: str, note: str | None, actor: str
) -> BankerApplication:
    app = await require(session, application_id)
    if app.status != ApplicationStatus.MANUAL_REVIEW:
        raise ApiException.invalid_transition(app.status)
    app.status = ApplicationStatus.ESCALATED
    session.add(app)
    await _publish(
        session,
        app,
        "ESCALATED",
        app.amount,
        app.term_months,
        app.annual_rate,
        None,
        actor,
        "OFFICER",
    )
    await session.commit()
    return app


async def override(
    session: AsyncSession, application_id: str, note: str | None, actor: str, roles: list[str]
) -> BankerApplication:
    app = await require(session, application_id)
    if app.status != ApplicationStatus.REJECTED or app.auto_outcome != AutoOutcome.AUTO_REJECTED:
        raise ApiException.invalid_transition(app.status)
    if not authority.can_override(roles, app.reason_codes):
        raise ApiException(
            409,
            "OVERRIDE_NOT_ALLOWED",
            "This refusal cannot be overridden.",
            details={"reasonCodes": app.reason_codes},
        )
    if note is None or len(note.strip()) < 10:
        raise ApiException.validation({"note": "Write a reason of at least 10 characters."})
    await _require_different_officer_than_kyc(session, app, actor)
    rate = app.annual_rate or pricing.rate_for(app.product, pricing.Grade.D)
    await _approve(session, app, app.amount, app.term_months, rate, actor, "MANAGER")
    await session.commit()
    return app


async def _require_different_officer_than_kyc(
    session: AsyncSession, app: BankerApplication, actor: str
) -> None:
    """Whoever verified a customer may not also decide that customer's loan (design 6.7)."""
    cases = (
        await session.exec(select(KycCase).where(KycCase.customer_id == app.customer_id))
    ).all()
    for case in cases:
        made = case.decision or {}
        if made.get("decision") == "VERIFIED" and made.get("decidedBy") == actor:
            raise ApiException(
                409,
                "SAME_OFFICER_AS_KYC",
                "You verified this customer's onboarding, so another banker must decide the loan.",
            )


async def offer_responded(session: AsyncSession, application_id: str, accepted: bool) -> None:
    app = await session.get(BankerApplication, application_id)
    if app is None or app.status != ApplicationStatus.COUNTER_OFFERED or app.offer is None:
        return
    if accepted:
        await _approve(
            session,
            app,
            app.offer["amount"],
            app.offer["termMonths"],
            app.offer.get("rate", app.annual_rate),
            app.offer.get("decidedBy", "system"),
            "OFFICER",
        )
    else:
        app.status = ApplicationStatus.CANCELLED
        session.add(app)
        await _publish(
            session,
            app,
            "CANCELLED",
            app.amount,
            app.term_months,
            app.annual_rate,
            "CUSTOMER_DECLINED",
            "system",
            "SYSTEM",
        )


async def _approve(session, app, amount, term, rate, actor, level) -> None:
    rate = rate or 0.0
    fee = money.disbursement_fee(amount)
    app.amount = amount
    app.term_months = term
    app.annual_rate = rate
    app.decision = {
        "type": "APPROVED",
        "amount": amount,
        "termMonths": term,
        "rate": rate,
        "fee": fee,
        "decidedBy": actor,
        "authorityLevel": level,
        "decidedAt": datetime.now(UTC).isoformat(),
    }
    app.status = ApplicationStatus.APPROVED
    session.add(app)
    await _publish(session, app, "APPROVED", amount, term, rate, None, actor, level)


async def _reject(session, app, reason_code, note, actor, level) -> None:
    app.decision = {
        "type": "REJECTED",
        "amount": app.amount,
        "termMonths": app.term_months,
        "rate": app.annual_rate or 0,
        "fee": 0,
        "reasonCode": reason_code,
        "note": note,
        "decidedBy": actor,
        "authorityLevel": level,
        "decidedAt": datetime.now(UTC).isoformat(),
    }
    app.status = ApplicationStatus.REJECTED
    session.add(app)
    await _publish(
        session,
        app,
        "REJECTED",
        app.amount,
        app.term_months,
        app.annual_rate,
        reason_code,
        actor,
        level,
    )


async def _counter_offer(session, app, amount, term, actor, roles) -> None:
    fields: dict[str, str] = {}
    if amount > app.amount:
        fields["amount"] = "A counter-offer can only lower the amount."
    if term < app.term_months:
        fields["termMonths"] = "A counter-offer can only extend the term."
    if amount <= 0:
        fields["amount"] = "Enter the amount you can offer."
    if fields:
        raise ApiException.validation(fields)
    rate = app.annual_rate or 0.0
    expires = (businessdate.today() + timedelta(days=OFFER_VALID_DAYS)).isoformat()
    emi = pricing.instalment(amount, rate, term)
    app.offer = {
        "amount": amount,
        "termMonths": term,
        "rate": rate,
        "emi": emi,
        "expiresOn": expires,
        "decidedBy": actor,
    }
    app.decision = {
        "type": "COUNTER_OFFERED",
        "amount": amount,
        "termMonths": term,
        "rate": rate,
        "fee": 0,
        "decidedBy": actor,
        "authorityLevel": authority.level_of(roles),
        "decidedAt": datetime.now(UTC).isoformat(),
    }
    app.status = ApplicationStatus.COUNTER_OFFERED
    session.add(app)
    payload = _decided_payload(
        app, "COUNTER_OFFERED", amount, term, rate, None, actor, authority.level_of(roles)
    )
    payload["offerExpiresOn"] = expires
    payload["offerEmi"] = emi
    await publish(
        session,
        event_types.LOAN_DECIDED,
        Correlation(customer_id=app.customer_id, application_id=app.id),
        payload,
    )


async def _publish(session, app, decision, amount, term, rate, reason_code, actor, level) -> None:
    await publish(
        session,
        event_types.LOAN_DECIDED,
        Correlation(customer_id=app.customer_id, application_id=app.id),
        _decided_payload(app, decision, amount, term, rate, reason_code, actor, level),
    )


def _decided_payload(
    app, decision, amount, term, rate, reason_code, actor, level
) -> dict[str, Any]:
    return {
        "applicationId": app.id,
        "decision": decision,
        "approvedAmount": amount,
        "termMonths": term,
        "annualRate": 0 if rate is None else pricing.rate_for_event(rate),
        "disbursementFee": money.disbursement_fee(amount) if decision == "APPROVED" else 0,
        "riskGrade": app.risk_grade,
        "creditScore": app.credit_score,
        "approvedBy": actor,
        "authorityLevel": level,
        "reasonCode": reason_code,
        "product": app.product,
        "collateralId": app.collateral_id,
        "decidedAt": datetime.now(UTC).isoformat(),
        "decidedOn": businessdate.today().isoformat(),
    }
