"""Everything C tells A and B (events 9, 11, 13, 14) — the publish side.

Each event carries the balance block the other apps need, so nobody has to call back and ask.
Ported from the Java ``ContractEvents``. These functions add to the outbox inside the caller's
transaction; the handler-registration side lives in ``handlers.py``.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import businessdate
from lendflow.core.events import Correlation, publish
from lendflow.core.events import types as event_types
from lendflow.domains.loan import schedules
from lendflow.models.collateral_pledge import CollateralPledge
from lendflow.models.contract import Contract
from lendflow.models.disbursement import DisbursementOrder
from lendflow.models.payment import Payment
from lendflow.models.schedule_item import ScheduleItem


def _correlation(contract: Contract) -> Correlation:
    return Correlation(
        customer_id=contract.customer_id,
        application_id=contract.application_id,
        contract_no=contract.contract_no,
    )


def schedule_rows(contract: Contract, items: list[ScheduleItem]) -> list[dict[str, Any]]:
    today = businessdate.today()
    disbursed = contract.disbursed_on is not None
    return [
        {
            "no": item.no,
            "dueDate": item.due_date.isoformat(),
            "principal": item.principal,
            "interest": item.interest,
            "amount": item.principal + item.interest,
            "paidAmount": item.paid_principal + item.paid_interest,
            "status": item.status_on(today, disbursed),
        }
        for item in items
    ]


def balances(contract: Contract, items: list[ScheduleItem]) -> dict[str, Any]:
    today = businessdate.today()
    live = contract.is_live()
    penalty = contract.penalty_outstanding()
    first = schedules.first_overdue(items, today)
    nxt = first or schedules.next_unpaid(items, today)
    next_due: dict[str, Any] | None = None
    if live and nxt is not None:
        next_due = {
            "dueDate": nxt.due_date.isoformat(),
            "amount": schedules.overdue_amount(items, today, penalty) if first else nxt.unpaid(),
        }
    return {
        "outstandingPrincipal": schedules.outstanding_principal(items),
        "totalOutstanding": schedules.total_outstanding(items, today, penalty) if live else 0,
        "overdueAmount": schedules.overdue_amount(items, today, penalty) if live else 0,
        "penaltyAccrued": penalty,
        "overdueInterest": schedules.overdue_interest(items, today),
        "lastDueDate": contract.last_due_date.isoformat() if contract.last_due_date else None,
        "dpd": contract.dpd,
        "debtGroup": contract.debt_group,
        "nextDue": next_due,
        "schedule": schedule_rows(contract, items),
    }


async def ready_for_signing(
    session: AsyncSession, contract: Contract, items: list[ScheduleItem]
) -> None:
    await publish(
        session,
        event_types.CONTRACT_READY_FOR_SIGNING,
        _correlation(contract),
        {
            "contractNo": contract.contract_no,
            "applicationId": contract.application_id,
            "product": contract.product,
            "principal": contract.principal,
            "annualRate": contract.rate,
            "termMonths": contract.term_months,
            "fee": contract.fee,
            "netAmount": contract.net_amount,
            "emi": contract.emi,
            "signDeadline": contract.sign_deadline.isoformat(),
            "collateralId": contract.collateral_id,
            "schedule": schedule_rows(contract, items),
        },
    )


async def status_changed(
    session: AsyncSession,
    contract: Contract,
    items: list[ScheduleItem],
    reason: str,
    reminder: dict[str, Any] | None,
) -> None:
    await publish(
        session,
        event_types.LOAN_STATUS_CHANGED,
        _correlation(contract),
        {
            "contractNo": contract.contract_no,
            "applicationId": contract.application_id,
            "status": contract.status,
            "reason": reason,
            "emi": contract.emi,
            "reminder": reminder,
            "balances": balances(contract, items),
        },
    )


async def disbursed(
    session: AsyncSession,
    contract: Contract,
    items: list[ScheduleItem],
    order: DisbursementOrder | None,
) -> None:
    await publish(
        session,
        event_types.LOAN_DISBURSED,
        _correlation(contract),
        {
            "contractNo": contract.contract_no,
            "applicationId": contract.application_id,
            "disbursedOn": contract.disbursed_on.isoformat() if contract.disbursed_on else None,
            "transactionRef": order.transaction_ref if order else None,
            "maker": order.maker if order else None,
            "checker": order.checker if order else None,
            "firstDueDate": contract.first_due_date.isoformat()
            if contract.first_due_date
            else None,
            "netAmount": contract.net_amount,
            "emi": contract.emi,
            "status": contract.status,
            "balances": balances(contract, items),
        },
    )
    await status_changed(session, contract, items, "DISBURSED", None)


async def repayment_received(
    session: AsyncSession, contract: Contract, items: list[ScheduleItem], payment: Payment
) -> None:
    await publish(
        session,
        event_types.LOAN_REPAYMENT_RECEIVED,
        _correlation(contract),
        {
            "contractNo": contract.contract_no,
            "applicationId": contract.application_id,
            "paymentId": payment.id,
            "amount": payment.amount,
            "type": payment.type,
            "source": payment.source,
            "valueDate": payment.value_date.isoformat(),
            "allocation": payment.allocation,
            "status": contract.status,
            "emi": contract.emi,
            "balances": balances(contract, items),
        },
    )


async def contract_signed(session: AsyncSession, contract: Contract, signed_at: date | str) -> None:
    await publish(
        session,
        event_types.CONTRACT_SIGNED,
        _correlation(contract),
        {
            "signedAt": str(signed_at),
            "signedOn": businessdate.today().isoformat(),
        },
    )


async def collateral_pledged(
    session: AsyncSession, contract: Contract, pledge: CollateralPledge
) -> None:
    await publish(
        session,
        event_types.COLLATERAL_PLEDGED,
        _correlation(contract),
        {
            "collateralId": pledge.collateral_id,
            "contractNo": contract.contract_no,
            "registrationNo": pledge.registration_no,
            "registeredAt": pledge.registered_on.isoformat() if pledge.registered_on else None,
            "maker": pledge.maker,
            "checker": pledge.checker,
        },
    )


async def collateral_released(
    session: AsyncSession, contract: Contract, pledge: CollateralPledge
) -> None:
    await publish(
        session,
        event_types.COLLATERAL_RELEASED,
        _correlation(contract),
        {
            "collateralId": pledge.collateral_id,
            "contractNo": contract.contract_no,
            "releasedAt": pledge.released_on.isoformat() if pledge.released_on else None,
            "releasedBy": pledge.released_by,
        },
    )
