"""Payments, early settlement and how money is allocated (design section 6.9, event 13).

Ported from the Java ``RepaymentService``. One path serves both the customer (paying in the app)
and operations (recording a payment); the ``source`` records which.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime

from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import audit, businessdate
from lendflow.core.errors import ApiException
from lendflow.core.formatting import vnd
from lendflow.core.ids import next_id
from lendflow.core.messages import msg
from lendflow.domains.loan import calculator, contracts, events, pledges, schedules
from lendflow.domains.loan.enums import ContractStatus, PaymentStatus, PaymentType
from lendflow.models.contract import Contract
from lendflow.models.payment import Payment
from lendflow.models.schedule_item import ScheduleItem

log = logging.getLogger(__name__)

_NOTE_MAX = 500


async def pay(
    session: AsyncSession,
    contract_no: str,
    *,
    payment_type: PaymentType,
    requested: int | None = None,
    source: str,
    recorded_by: str | None = None,
    roles: list[str] | None = None,
    note: str | None = None,
    payment_id: str | None = None,
    value_date: date | None = None,
) -> Payment:
    contract = await contracts.require(session, contract_no)
    contracts.require_payable(contract)
    pid = payment_id or await next_id(session, "PAY")
    existing = await session.get(Payment, pid)
    if existing is not None:
        return existing

    note = (note or "").strip() or None
    if note is not None and len(note) > _NOTE_MAX:
        raise ApiException.validation({"note": f"A note is at most {_NOTE_MAX} characters."})
    today = value_date or businessdate.today()
    items = await contracts.schedule_of(session, contract_no)

    quote = None
    clears_the_loan = False
    if payment_type == PaymentType.SETTLEMENT:
        quote = contracts.settlement_quote(contract, items)
        amount = quote.total
    else:
        amount = requested or 0
        if amount <= 0:
            raise ApiException(
                422,
                "VALIDATION",
                msg("PAYMENT_AMOUNT_REQUIRED"),
                fields={"amount": msg("PAYMENT_AMOUNT_REQUIRED")},
            )
        maximum = schedules.total_outstanding(items, today, contract.penalty_outstanding())
        if amount > maximum:
            message = msg("PAYMENT_EXCEEDS", max=vnd(maximum))
            raise ApiException(422, "PAYMENT_EXCEEDS", message, fields={"amount": message})
        clears_the_loan = amount == maximum

    payment = Payment(
        id=pid,
        contract_no=contract_no,
        customer_id=contract.customer_id,
        type=payment_type,
        source=source,
        amount=amount,
        value_date=today,
        created_at=datetime.now(UTC),
        recorded_by=recorded_by,
    )
    session.add(payment)

    if payment_type == PaymentType.SETTLEMENT and quote is not None:
        _settle(contract, items, payment, quote, today)
    else:
        if clears_the_loan:
            schedules.drop_later_interest(items, today)
        payment.allocation = schedules.allocate(contract, items, amount, today)
        session.add_all(items)
        still_overdue = bool(schedules.overdue_items(items, today))
        if not still_overdue:
            contract.dpd = 0
            contract.debt_group = calculator.debt_group(0)
        if all(item.unpaid() <= 0 for item in items):
            contract.status = ContractStatus.CLOSED
            contract.closed_on = today
        elif not still_overdue:
            contract.status = ContractStatus.ACTIVE

    payment.status = PaymentStatus.COMPLETED
    session.add(payment)
    session.add(contract)
    if contract.status in (ContractStatus.CLOSED, ContractStatus.SETTLED):
        await pledges.schedule_release(session, contract)
    if note is not None:
        audit.record(
            session,
            audit.PAYMENT,
            payment.id,
            "RECORDED",
            actor=recorded_by or audit.SYSTEM,
            roles=roles,
            to_status=payment.status,
            reason=note,
        )
    await events.repayment_received(session, contract, items, payment)
    await session.commit()
    log.info(
        "payment booked id=%s contractNo=%s amount=%d status=%s",
        pid,
        contract_no,
        amount,
        contract.status,
    )
    return payment


def _settle(
    contract: Contract, items: list[ScheduleItem], payment: Payment, quote, today: date
) -> None:
    overdue_int = schedules.overdue_interest(items, today)
    overdue_prin = schedules.overdue_principal(items, today)
    payment.allocation = {
        "penalty": quote.penalty,
        "overdueInterest": overdue_int,
        "overduePrincipal": overdue_prin,
        "interest": quote.accrued_interest - overdue_int,
        "principal": quote.outstanding_principal - overdue_prin,
        "fee": quote.fee,
    }
    contract.penalty_paid = contract.penalty_accrued
    for item in items:
        item.paid_principal = item.principal
        if item.due_date < today:
            item.paid_interest = item.interest
        else:
            # Interest for months the customer no longer uses the money is not charged.
            item.interest = item.paid_interest
    contract.status = ContractStatus.SETTLED
    contract.settled_on = today
    contract.dpd = 0
    contract.debt_group = 1


async def settlement_quote(session: AsyncSession, contract_no: str):
    contract = await contracts.require(session, contract_no)
    contracts.require_payable(contract)
    items = await contracts.schedule_of(session, contract_no)
    return contracts.settlement_quote(contract, items)
