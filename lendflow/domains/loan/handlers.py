"""Loan-domain event handlers: a contract is drawn up when an application is approved,
and an appraised collateral is remembered so its security can be registered.

Kept separate from ``events.py`` (the publish side) so that service modules can publish without a
circular import. Registered via ``register_handlers``.
"""

from __future__ import annotations

from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core.events import EventEnvelope, on
from lendflow.core.events import types as event_types
from lendflow.domains.loan import contracts, pledges
from lendflow.models.customer import Customer


def register_handlers() -> None:
    @on(event_types.LOAN_DECIDED, name="loan-create-contract")
    async def _create_contract(session: AsyncSession, envelope: EventEnvelope) -> None:
        payload = envelope.payload
        if payload.get("decision") != "APPROVED":
            return
        customer_id = envelope.correlation.customer_id or ""
        borrower = None
        customer = await session.get(Customer, customer_id) if customer_id else None
        if customer is not None and customer.id_card:
            borrower = (customer.id_card.get("ocr") or {}).get("fullName")
        await contracts.create_from_decision(
            session,
            customer_id=customer_id,
            application_id=payload["applicationId"],
            product=payload["product"],
            amount=payload["approvedAmount"],
            term_months=payload["termMonths"],
            annual_rate=payload["annualRate"],
            fee=payload.get("disbursementFee", 0),
            collateral_id=payload.get("collateralId"),
            borrower_name=borrower,
        )

    @on(event_types.COLLATERAL_APPRAISED, name="loan-record-appraisal")
    async def _record_appraisal(session: AsyncSession, envelope: EventEnvelope) -> None:
        await pledges.record_appraisal(
            session,
            envelope.correlation.customer_id or "",
            envelope.payload.get("applicationId") or envelope.correlation.application_id,
            envelope.payload,
        )
