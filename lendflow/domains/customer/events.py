"""Everything A learns from B about a loan arrives here (design section 5, events 5 and 6).

Each handler updates A's copy of the application and leaves a notification. Registered via
``register_handlers`` so the app wires them at startup and tests re-register after a reset.
The contract row is shared with C, so from C only the reminder and the security are handled here.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import money, reasontext
from lendflow.core.events import EventEnvelope, on
from lendflow.core.events import types as event_types
from lendflow.core.formatting import date_text, vnd
from lendflow.domains.customer import notifications
from lendflow.domains.customer.enums import (
    ApplicationStatus,
    CollateralStatus,
    CollateralType,
    OnboardingStatus,
)
from lendflow.models.collateral import Collateral
from lendflow.models.customer import Customer
from lendflow.models.document import DocumentRecord
from lendflow.models.loan import LoanRequest

log = logging.getLogger(__name__)


async def _record_refusals(
    session: AsyncSession, customer_id: str, refused: list[dict] | None
) -> None:
    if not refused:
        return
    by_id = {r.get("id"): r for r in refused}
    docs = (
        await session.exec(
            select(DocumentRecord)
            .where(DocumentRecord.customer_id == customer_id)
            .where(col(DocumentRecord.deleted).is_(False))
        )
    ).all()
    for doc in docs:
        verdict = by_id.get(doc.id)
        if verdict is None:
            continue
        doc.review_verdict = "REJECTED"
        doc.review_reason = verdict.get("reasonCode") or "OTHER"
        doc.review_note = verdict.get("note")
        doc.reviewed_at = datetime.now(UTC)
        session.add(doc)


def register_handlers() -> None:
    @on(event_types.CUSTOMER_KYC_DECIDED, name="customer-kyc-decided")
    async def _kyc_decided(session: AsyncSession, envelope: EventEnvelope) -> None:
        payload = envelope.payload
        customer = await session.get(Customer, envelope.correlation.customer_id or "")
        if customer is None:
            return
        customer.syncing = False
        customer.kyc_level = payload.get("kycLevel")
        if payload.get("amlResult"):
            customer.aml_result = payload["amlResult"]
        decision = payload["decision"]
        link = "/app/onboarding/status"
        if decision == "VERIFIED":
            customer.status = OnboardingStatus.VERIFIED
            customer.verified_at = datetime.now(UTC)
            customer.info_request = None
            await notifications.add(
                session,
                customer.id,
                "Your account is verified",
                "You can now apply for a loan.",
                "/app/loans/apply",
            )
        elif decision == "REJECTED":
            reason = payload.get("reasonCode") or "OTHER"
            customer.status = OnboardingStatus.REJECTED
            customer.rejection = {"reasonCode": reason, "message": reasontext.text_for(reason)}
            await notifications.add(
                session, customer.id, "Application not approved", reasontext.text_for(reason), link
            )
        elif decision == "INFO_REQUESTED":
            customer.info_request_rounds += 1
            customer.status = OnboardingStatus.INFO_REQUESTED
            customer.info_request = {
                "docTypes": payload.get("requestedDocTypes") or [],
                "note": payload.get("note") or "",
                "requestedAt": payload.get("decidedAt") or datetime.now(UTC).isoformat(),
                "round": customer.info_request_rounds,
            }
            docs = (
                await session.exec(
                    select(DocumentRecord)
                    .where(DocumentRecord.customer_id == customer.id)
                    .where(col(DocumentRecord.deleted).is_(False))
                )
            ).all()
            for doc in docs:
                doc.after_info_request = False
                session.add(doc)
            await _record_refusals(session, customer.id, payload.get("refusedDocuments"))
            await notifications.add(
                session,
                customer.id,
                "More information needed",
                "The bank needs more documents to verify your account.",
                link,
            )
        else:
            log.warning("unknown kyc decision %s", decision)
        session.add(customer)
        await session.commit()

    @on(event_types.LOAN_ASSESSED, name="customer-loan-assessed")
    async def _assessed(session: AsyncSession, envelope: EventEnvelope) -> None:
        payload = envelope.payload
        request = await session.get(LoanRequest, payload["applicationId"])
        if request is None:
            return
        request.assessment = {
            "score": payload["creditScore"],
            "grade": payload["riskGrade"],
            "dti": payload["dti"],
            "outcome": payload["outcome"],
            "reasonCodes": payload.get("reasonCodes") or [],
        }
        if payload["outcome"] == "MANUAL_REVIEW":
            request.move_to(ApplicationStatus.MANUAL_REVIEW, "Sent to a credit officer")
            request.syncing = False
        session.add(request)
        if payload.get("collateralStatus") == "UNDER_APPRAISAL" and payload.get("collateralId"):
            collateral = await session.get(Collateral, payload["collateralId"])
            if collateral is not None and collateral.status == CollateralStatus.DECLARED:
                collateral.status = CollateralStatus.UNDER_APPRAISAL
                session.add(collateral)
        await session.commit()

    @on(event_types.LOAN_DECIDED, name="customer-loan-decided")
    async def _decided(session: AsyncSession, envelope: EventEnvelope) -> None:
        payload = envelope.payload
        request = await session.get(LoanRequest, payload["applicationId"])
        if request is None:
            return
        link = f"/app/loans/applications/{request.id}"
        decided_at = payload.get("decidedAt")
        decision = payload["decision"]

        if decision == "APPROVED":
            request.amount = payload["approvedAmount"]
            request.term_months = payload["termMonths"]
            request.decision = {
                "amount": payload["approvedAmount"],
                "termMonths": payload["termMonths"],
                "rate": payload["annualRate"],
                "fee": payload.get("disbursementFee", 0),
                "decidedAt": decided_at,
                "reasonCode": None,
                "message": None,
            }
            request.move_to(ApplicationStatus.APPROVED, f"Approved by {payload.get('approvedBy')}")
            request.syncing = True
            await notifications.add(
                session,
                request.customer_id,
                "Loan approved",
                f"Your loan of {vnd(payload['approvedAmount'])} is approved. "
                "We're preparing your contract.",
                link,
            )
        elif decision == "REJECTED":
            reason = payload.get("reasonCode") or "BANKER_DECLINED"
            request.decision = {
                "amount": request.amount,
                "termMonths": request.term_months,
                "rate": 0,
                "fee": 0,
                "decidedAt": decided_at,
                "reasonCode": reason,
                "message": reasontext.text_for(reason),
            }
            request.move_to(ApplicationStatus.REJECTED, "Declined")
            request.syncing = False
            await notifications.add(
                session,
                request.customer_id,
                "Loan application not approved",
                reasontext.text_for(reason),
                link,
            )
        elif decision == "COUNTER_OFFERED":
            emi = payload.get("offerEmi") or money.instalment(
                payload["approvedAmount"], payload["annualRate"], payload["termMonths"]
            )
            request.offer = {
                "amount": payload["approvedAmount"],
                "termMonths": payload["termMonths"],
                "rate": payload["annualRate"],
                "emi": emi,
                "expiresOn": payload.get("offerExpiresOn"),
            }
            amount_text = vnd(payload["approvedAmount"])
            months = payload["termMonths"]
            request.move_to(
                ApplicationStatus.COUNTER_OFFERED,
                f"Counter-offer: {amount_text} over {months} months",
            )
            request.syncing = False
            expires = payload.get("offerExpiresOn")
            by_when = date_text(date.fromisoformat(expires)) if expires else "soon"
            await notifications.add(
                session,
                request.customer_id,
                "You have a new offer",
                f"We can offer {amount_text} over {months} months. Reply by {by_when}.",
                link,
            )
        elif decision == "CANCELLED":
            request.move_to(ApplicationStatus.CANCELLED, payload.get("reasonCode"))
            request.syncing = False
            if payload.get("reasonCode") == "OFFER_EXPIRED":
                await notifications.add(
                    session,
                    request.customer_id,
                    "Offer expired",
                    f"The offer for {request.id} has expired.",
                    link,
                )
        elif decision == "ESCALATED":
            request.move_to(ApplicationStatus.ESCALATED, "Escalated to a credit manager")
            request.syncing = False
        else:
            log.warning("unknown loan decision %s", decision)

        session.add(request)
        await session.commit()

    @on(event_types.LOAN_STATUS_CHANGED, name="customer-payment-reminder")
    async def _reminder(session: AsyncSession, envelope: EventEnvelope) -> None:
        reminder = envelope.payload.get("reminder")
        customer_id = envelope.correlation.customer_id
        if not reminder or not customer_id:
            return
        due = date_text(date.fromisoformat(reminder["dueDate"]))
        await notifications.add(
            session,
            customer_id,
            "Payment due soon",
            f"Instalment {reminder['no']} of {vnd(reminder['amount'])} is due on {due}.",
            f"/app/contracts/{envelope.payload['contractNo']}",
        )

    @on(event_types.COLLATERAL_APPRAISED, name="customer-collateral-appraised")
    async def _appraised(session: AsyncSession, envelope: EventEnvelope) -> None:
        payload = envelope.payload
        collateral = await session.get(Collateral, payload["collateralId"])
        if collateral is None:
            return
        link = f"/app/loans/applications/{collateral.application_id}"
        kind = "car" if collateral.type == CollateralType.CAR else "property"
        if payload["outcome"] == "REJECTED":
            collateral.status = CollateralStatus.REJECTED
            collateral.rejection_reason = payload.get("rejectionReason") or "not eligible"
            title = "Collateral not accepted"
            body = f"We could not accept your {kind}: {collateral.rejection_reason}."
        elif payload["outcome"] == "EXPIRED":
            collateral.status = CollateralStatus.EXPIRED
            title = "Valuation expired"
            body = f"The valuation of your {kind} is no longer valid."
        else:
            collateral.status = CollateralStatus.APPRAISED
            collateral.appraisal = {
                "value": payload["value"],
                "maxLtv": payload["maxLtv"],
                "maxAmount": payload["maxAmount"],
                "validUntil": payload["validUntil"],
                "appraisedAt": payload["appraisedAt"],
                "note": payload.get("note") or "",
            }
            title = "Collateral appraised"
            body = f"Your {kind} was appraised at {vnd(payload['value'])}."
        session.add(collateral)
        await notifications.add(session, collateral.customer_id, title, body, link)

    @on(event_types.COLLATERAL_PLEDGED, name="customer-collateral-pledged")
    async def _pledged(session: AsyncSession, envelope: EventEnvelope) -> None:
        payload = envelope.payload
        collateral = await session.get(Collateral, payload["collateralId"])
        if collateral is None:
            return
        collateral.status = CollateralStatus.PLEDGED
        collateral.pledge = {
            "registrationNo": payload["registrationNo"],
            "registeredAt": payload["registeredAt"],
        }
        session.add(collateral)
        await notifications.add(
            session,
            collateral.customer_id,
            "Collateral registered",
            f"Your collateral was registered as security for {payload['contractNo']}.",
            f"/app/contracts/{payload['contractNo']}",
        )

    @on(event_types.COLLATERAL_RELEASED, name="customer-collateral-released")
    async def _released(session: AsyncSession, envelope: EventEnvelope) -> None:
        payload = envelope.payload
        collateral = await session.get(Collateral, payload["collateralId"])
        if collateral is None:
            return
        collateral.status = CollateralStatus.RELEASED
        collateral.released_at = date.fromisoformat(payload["releasedAt"])
        session.add(collateral)
        await notifications.add(
            session,
            collateral.customer_id,
            "Collateral released",
            f"Your collateral for {payload['contractNo']} has been released.",
            f"/app/contracts/{payload['contractNo']}",
        )
