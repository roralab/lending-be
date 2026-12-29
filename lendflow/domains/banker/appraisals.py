"""Collateral appraisal (design sections 6.10 and 7.4, event 15).

The appraiser sets a value or refuses the asset; the value and the loan-to-value decide how much
can be lent. Ported from the Java ``AppraisalService`` and ``CollateralRules``.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import audit, businessdate
from lendflow.core.dates import add_months, add_working_days
from lendflow.core.errors import ApiException
from lendflow.core.events import Correlation, publish
from lendflow.core.events import types as event_types
from lendflow.core.formatting import vnd
from lendflow.core.ids import next_id
from lendflow.domains.banker import personas
from lendflow.domains.banker.enums import ApplicationStatus, AppraisalStatus
from lendflow.domains.customer import rules
from lendflow.domains.customer.enums import CollateralType
from lendflow.models.appraisal import Appraisal
from lendflow.models.banker_application import BankerApplication

log = logging.getLogger(__name__)

# Working days the appraiser has (R-COL-2).
SLA_WORKING_DAYS = 3
# The highest loan is rounded down to 10 million VND (R-COL-3).
AMOUNT_ROUNDING = 10_000_000

_NOTE_MAX = 500
_REASON_MAX = 255


def max_ltv(collateral_type: str) -> int:
    return rules.COLLATERAL[CollateralType(collateral_type)].max_ltv


def max_amount(collateral_type: str, value: int) -> int:
    """Whole VND throughout, so a loan-to-value exactly at the limit is never lost to rounding."""
    return value * max_ltv(collateral_type) // 100 // AMOUNT_ROUNDING * AMOUNT_ROUNDING


def late(appraisal: Appraisal) -> bool:
    return (
        appraisal.status == AppraisalStatus.UNDER_APPRAISAL
        and appraisal.due_on < businessdate.today()
    )


async def for_collateral(session: AsyncSession, collateral_id: str | None) -> Appraisal | None:
    if collateral_id is None:
        return None
    return (
        await session.exec(select(Appraisal).where(Appraisal.collateral_id == collateral_id))
    ).first()


async def for_customer(session: AsyncSession, customer_id: str) -> list[Appraisal]:
    rows = (
        await session.exec(
            select(Appraisal)
            .where(Appraisal.customer_id == customer_id)
            .order_by(col(Appraisal.id).desc())
        )
    ).all()
    return list(rows)


async def require(session: AsyncSession, appraisal_id: str) -> Appraisal:
    appraisal = await session.get(Appraisal, appraisal_id)
    if appraisal is None:
        raise ApiException.not_found("Appraisal")
    return appraisal


async def queue(session: AsyncSession, status: AppraisalStatus | None) -> list[Appraisal]:
    rows = (
        await session.exec(
            select(Appraisal)
            .where(Appraisal.status == (status or AppraisalStatus.UNDER_APPRAISAL))
            .order_by(col(Appraisal.created_on), col(Appraisal.id))
        )
    ).all()
    return list(rows)


async def open_job(session: AsyncSession, application: BankerApplication) -> None:
    """Open the job as soon as a secured application reaches manual review."""
    collateral = application.collateral
    if collateral is None or application.collateral_id is None:
        return
    if await for_collateral(session, application.collateral_id) is not None:
        return
    today = businessdate.today()
    appraisal = Appraisal(
        id=await next_id(session, "APR"),
        collateral_id=application.collateral_id,
        application_id=application.id,
        customer_id=application.customer_id,
        type=collateral["type"],
        description=collateral.get("description"),
        declared_value=collateral.get("estimatedValue") or 0,
        manufacture_year=collateral.get("manufactureYear"),
        ownership=collateral.get("ownership"),
        documents=collateral.get("documents") or [],
        created_on=today,
        due_on=add_working_days(today, SLA_WORKING_DAYS),
        persona=application.persona,
    )
    session.add(appraisal)
    audit.record(
        session,
        audit.APPRAISAL,
        appraisal.id,
        "ASSIGNED",
        to_status=appraisal.status,
        reason=f"Appraisal due {appraisal.due_on.isoformat()}",
    )
    log.info("appraisal opened id=%s collateralId=%s", appraisal.id, appraisal.collateral_id)


async def open_missing(session: AsyncSession) -> int:
    """Open the job for secured applications that reached a banker before appraisals existed."""
    waiting = (
        await session.exec(
            select(BankerApplication)
            .where(
                col(BankerApplication.status).in_(
                    [ApplicationStatus.MANUAL_REVIEW, ApplicationStatus.ESCALATED]
                )
            )
            .where(col(BankerApplication.collateral_id).is_not(None))
            .where(
                col(BankerApplication.collateral_id).not_in(select(col(Appraisal.collateral_id)))
            )
        )
    ).all()
    for application in waiting:
        await open_job(session, application)
    return len(waiting)


def suggested_value(appraisal: Appraisal) -> int | None:
    """What this test persona's collateral is expected to be worth, as a hint for the tester."""
    persona = personas.by_key(appraisal.persona)
    expected = persona.appraisal if persona is not None else None
    if not expected or expected.get("type") != appraisal.type:
        return None
    return expected.get("value")


async def submit(
    session: AsyncSession,
    appraisal_id: str,
    *,
    outcome: str | None,
    value: int | None,
    note: str | None,
    rejection_reason: str | None,
    actor: str,
    roles: list[str],
) -> Appraisal:
    appraisal = await require(session, appraisal_id)
    # Two appraisers may answer at the same moment: only the first one counts.
    await session.refresh(appraisal, with_for_update=True)
    if appraisal.status != AppraisalStatus.UNDER_APPRAISAL:
        raise ApiException.invalid_transition(appraisal.status)

    note = (note or "").strip() or None
    reason = (rejection_reason or "").strip()
    fields: dict[str, str] = {}
    if note is not None and len(note) > _NOTE_MAX:
        fields["note"] = f"A note is at most {_NOTE_MAX} characters."
    if outcome == AppraisalStatus.REJECTED:
        if not reason:
            fields["rejectionReason"] = "Say why the collateral is not accepted."
        elif len(reason) > _REASON_MAX:
            fields["rejectionReason"] = f"A reason is at most {_REASON_MAX} characters."
    elif outcome == AppraisalStatus.APPRAISED:
        if value is None or value <= 0:
            fields["value"] = "Enter the appraised value in VND."
    else:
        fields["outcome"] = "Choose Appraised or Not accepted."
    if fields:
        raise ApiException.validation(fields)

    if outcome == AppraisalStatus.REJECTED:
        appraisal.rejection_reason = reason
    else:
        rule = rules.COLLATERAL[CollateralType(appraisal.type)]
        if rules.car_too_old(appraisal.manufacture_year, businessdate.today().year) and (
            appraisal.type == CollateralType.CAR
        ):
            raise ApiException(
                422,
                "COLLATERAL_NOT_ELIGIBLE",
                "A car older than 10 years cannot be accepted as collateral.",
                details={"manufactureYear": appraisal.manufacture_year},
            )
        appraisal.value = value
        appraisal.max_ltv = rule.max_ltv
        appraisal.max_amount = max_amount(appraisal.type, value or 0)
        appraisal.valid_until = add_months(businessdate.today(), rule.validity_months)

    appraisal.status = AppraisalStatus(outcome)
    appraisal.appraiser = actor
    appraisal.appraised_at = datetime.now(UTC)
    appraisal.note = note
    session.add(appraisal)
    await _publish(session, appraisal)
    audit.record(
        session,
        audit.APPRAISAL,
        appraisal.id,
        appraisal.status,
        actor=actor,
        roles=roles,
        from_status=AppraisalStatus.UNDER_APPRAISAL,
        to_status=appraisal.status,
        reason=appraisal.rejection_reason or note,
    )
    await session.commit()
    log.info("appraisal done id=%s outcome=%s by=%s", appraisal.id, appraisal.status, actor)
    return appraisal


async def expire(session: AsyncSession, today: date) -> int:
    """A valuation past its validity date expires (R-COL-6)."""
    rows = (
        await session.exec(
            select(Appraisal)
            .where(Appraisal.status == AppraisalStatus.APPRAISED)
            .where(col(Appraisal.valid_until) < today)
        )
    ).all()
    for appraisal in rows:
        appraisal.status = AppraisalStatus.EXPIRED
        session.add(appraisal)
        audit.record(
            session,
            audit.APPRAISAL,
            appraisal.id,
            "EXPIRED",
            from_status=AppraisalStatus.APPRAISED,
            to_status=AppraisalStatus.EXPIRED,
            reason="Valuation validity ran out",
        )
        # Once the loan is approved the valuation has done its job: the security over the
        # collateral must not be disturbed while the loan runs.
        application = await session.get(BankerApplication, appraisal.application_id)
        if application is None or application.status != ApplicationStatus.APPROVED:
            await _publish(session, appraisal)
    return len(rows)


async def cancel_for(session: AsyncSession, application: BankerApplication) -> None:
    """Drop the job when the application is refused, cancelled or withdrawn."""
    appraisal = await for_collateral(session, application.collateral_id)
    if appraisal is None or appraisal.status != AppraisalStatus.UNDER_APPRAISAL:
        return
    appraisal.status = AppraisalStatus.EXPIRED
    session.add(appraisal)
    audit.record(
        session,
        audit.APPRAISAL,
        appraisal.id,
        "CANCELLED",
        from_status=AppraisalStatus.UNDER_APPRAISAL,
        to_status=AppraisalStatus.EXPIRED,
        reason=f"Application {application.id} is no longer open",
    )


async def require_ready(session: AsyncSession, application: BankerApplication, amount: int) -> None:
    """A secured loan needs a valuation and stays inside the loan-to-value (R-COL-4, R-COL-5)."""
    if application.collateral_id is None:
        return
    appraisal = await for_collateral(session, application.collateral_id)
    if appraisal is None or appraisal.status != AppraisalStatus.APPRAISED:
        raise ApiException(
            409,
            "COLLATERAL_NOT_APPRAISED",
            "The collateral must be appraised first.",
            details={"appraisalStatus": appraisal.status if appraisal else None},
        )
    if appraisal.max_amount is not None and amount > appraisal.max_amount:
        raise ApiException(
            409,
            "LTV_EXCEEDED",
            f"The valuation allows at most {vnd(appraisal.max_amount)}. Offer that amount instead.",
            details={"maxAmount": appraisal.max_amount, "maxLtv": appraisal.max_ltv},
        )


async def _publish(session: AsyncSession, appraisal: Appraisal) -> None:
    payload: dict[str, Any] = {
        "collateralId": appraisal.collateral_id,
        "applicationId": appraisal.application_id,
        "appraisalId": appraisal.id,
        "outcome": appraisal.status,
        "value": appraisal.value or 0,
        "maxLtv": appraisal.max_ltv or max_ltv(appraisal.type),
        "maxAmount": appraisal.max_amount or 0,
        "validUntil": appraisal.valid_until.isoformat() if appraisal.valid_until else None,
        "appraisedBy": appraisal.appraiser,
        "appraisedAt": appraisal.appraised_at.isoformat() if appraisal.appraised_at else None,
        "note": appraisal.note,
        "rejectionReason": appraisal.rejection_reason,
        "collateralType": appraisal.type,
    }
    await publish(
        session,
        event_types.COLLATERAL_APPRAISED,
        Correlation(customer_id=appraisal.customer_id, application_id=appraisal.application_id),
        payload,
    )
