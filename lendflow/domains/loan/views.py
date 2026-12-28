"""Turning contract rows into the customer and operations JSON shapes."""

from __future__ import annotations

from datetime import datetime

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import audit, businessdate
from lendflow.domains.customer import views as customer_views
from lendflow.domains.loan import contracts as contract_service
from lendflow.domains.loan import events, pledges, schedules
from lendflow.domains.loan.enums import PledgeStatus
from lendflow.domains.loan.schemas import (
    CollateralView,
    ContractDetail,
    ContractSummary,
    ContractView,
    CustomerPaymentView,
    EodRunView,
    OpsPaymentView,
    OrderView,
)
from lendflow.models.collateral import Collateral
from lendflow.models.collateral_pledge import CollateralPledge
from lendflow.models.contract import Contract
from lendflow.models.disbursement import DisbursementOrder, EodRun
from lendflow.models.payment import Payment
from lendflow.models.schedule_item import ScheduleItem


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment is not None else None


async def _payments(session: AsyncSession, contract_no: str) -> list[Payment]:
    rows = (
        await session.exec(
            select(Payment)
            .where(Payment.contract_no == contract_no)
            .order_by(col(Payment.created_at))
        )
    ).all()
    return list(rows)


async def _collateral_view(session: AsyncSession, contract: Contract):
    if contract.collateral_id is None:
        return None
    row = await session.get(Collateral, contract.collateral_id)
    return await customer_views.collateral_view(session, row) if row is not None else None


async def ops_collateral(session: AsyncSession, pledge: CollateralPledge) -> CollateralView:
    notes = await audit.notes(session, audit.COLLATERAL, [pledge.collateral_id])
    return CollateralView(
        collateral_id=pledge.collateral_id,
        contract_no=pledge.contract_no,
        customer_id=pledge.customer_id,
        type=pledge.type,
        status=pledge.status,
        value=pledge.value,
        max_ltv=pledge.max_ltv,
        max_amount=pledge.max_amount,
        valid_until=pledge.valid_until.isoformat() if pledge.valid_until else None,
        registration_no=pledge.registration_no,
        registered_on=pledge.registered_on.isoformat() if pledge.registered_on else None,
        maker=pledge.maker,
        checker=pledge.checker,
        released_on=pledge.released_on.isoformat() if pledge.released_on else None,
        release_due_on=pledge.release_due_on.isoformat() if pledge.release_due_on else None,
        release_sla_breached=pledges.release_late(pledge),
        note=notes.get(pledge.collateral_id),
    )


async def _pledge_of(session: AsyncSession, contract: Contract) -> CollateralPledge | None:
    if contract.collateral_id is None:
        return None
    return await session.get(CollateralPledge, contract.collateral_id)


def customer_payment(payment: Payment) -> CustomerPaymentView:
    allocation = None
    if payment.allocation is not None:
        allocation = {
            "penalty": payment.allocation.get("penalty") or 0,
            "overdueInterest": payment.allocation.get("overdueInterest") or 0,
            "overduePrincipal": payment.allocation.get("overduePrincipal") or 0,
            "interest": payment.allocation.get("interest") or 0,
            "principal": payment.allocation.get("principal") or 0,
        }
    return CustomerPaymentView(
        id=payment.id,
        type=payment.type,
        amount=payment.amount,
        created_at=payment.created_at.isoformat(),
        status=payment.status,
        allocation=allocation,
    )


async def customer_contract(session: AsyncSession, contract: Contract) -> ContractView:
    items = await contract_service.schedule_of(session, contract.contract_no)
    balances = events.balances(contract, items)
    payments = [customer_payment(p) for p in await _payments(session, contract.contract_no)]
    return ContractView(
        contract_no=contract.contract_no,
        application_id=contract.application_id,
        product=contract.product,
        principal=contract.principal,
        rate=contract.rate,
        term_months=contract.term_months,
        fee=contract.fee,
        net_amount=contract.net_amount,
        emi=contract.emi,
        status=contract.status,
        created_at=contract.created_at.isoformat(),
        sign_deadline=contract.sign_deadline.isoformat(),
        signed_at=_iso(contract.signed_at),
        disbursed_at=contract.disbursed_on.isoformat() if contract.disbursed_on else None,
        first_due_date=contract.first_due_date.isoformat() if contract.first_due_date else None,
        outstanding_principal=balances["outstandingPrincipal"],
        total_outstanding=balances["totalOutstanding"],
        overdue_amount=balances["overdueAmount"],
        penalty_accrued=balances["penaltyAccrued"],
        dpd=contract.dpd,
        debt_group=contract.debt_group,
        next_due=balances["nextDue"],
        schedule=balances["schedule"],
        payments=payments,
        collateral=await _collateral_view(session, contract),
        syncing=False,
    )


async def _summary(
    session: AsyncSession, contract: Contract, items: list[ScheduleItem]
) -> ContractSummary:
    today = businessdate.today()
    live = contract.is_live()
    penalty = contract.penalty_outstanding()
    first = schedules.first_overdue(items, today)
    nxt = first or schedules.next_unpaid(items, today)
    pledge = await _pledge_of(session, contract)
    in_place = (PledgeStatus.PLEDGED, PledgeStatus.RELEASED)
    collateral_pending = contract.collateral_id is not None and (
        pledge is None or pledge.status not in in_place
    )
    return ContractSummary(
        contract_no=contract.contract_no,
        application_id=contract.application_id,
        customer_id=contract.customer_id,
        borrower_name=contract.borrower_name,
        product=contract.product,
        principal=contract.principal,
        rate=contract.rate,
        term_months=contract.term_months,
        emi=contract.emi,
        status=contract.status,
        disbursed_on=contract.disbursed_on.isoformat() if contract.disbursed_on else None,
        first_due_date=contract.first_due_date.isoformat() if contract.first_due_date else None,
        outstanding_principal=schedules.outstanding_principal(items),
        total_outstanding=schedules.total_outstanding(items, today, penalty) if live else 0,
        overdue_amount=schedules.overdue_amount(items, today, penalty) if live else 0,
        penalty_accrued=penalty,
        dpd=contract.dpd,
        debt_group=contract.debt_group,
        next_due_date=nxt.due_date.isoformat() if (live and nxt is not None) else None,
        sign_deadline=contract.sign_deadline.isoformat(),
        collateral_pending=collateral_pending,
        collateral_status=pledge.status if pledge else None,
    )


async def ops_summary(session: AsyncSession, contract: Contract) -> ContractSummary:
    items = await contract_service.schedule_of(session, contract.contract_no)
    return await _summary(session, contract, items)


async def ops_payment(session: AsyncSession, payment: Payment) -> OpsPaymentView:
    notes = await audit.notes(session, audit.PAYMENT, [payment.id])
    return _ops_payment(payment, notes)


def _ops_payment(payment: Payment, notes: dict[str, str]) -> OpsPaymentView:
    return OpsPaymentView(
        id=payment.id,
        type=payment.type,
        source=payment.source,
        amount=payment.amount,
        value_date=payment.value_date.isoformat(),
        status=payment.status,
        allocation=payment.allocation,
        created_at=payment.created_at.isoformat(),
        recorded_by=payment.recorded_by,
        note=notes.get(payment.id),
    )


def order_view(order: DisbursementOrder) -> OrderView:
    return OrderView(
        id=order.id,
        contract_no=order.contract_no,
        maker=order.maker,
        checker=order.checker,
        status=order.status,
        amount=order.amount,
        created_at=order.created_at.isoformat(),
        decided_at=_iso(order.decided_at),
        reject_reason=order.reject_reason,
        transaction_ref=order.transaction_ref,
        note=order.note,
    )


async def ops_detail(session: AsyncSession, contract: Contract) -> ContractDetail:
    items = await contract_service.schedule_of(session, contract.contract_no)
    summary = await _summary(session, contract, items)
    orders = (
        await session.exec(
            select(DisbursementOrder)
            .where(DisbursementOrder.contract_no == contract.contract_no)
            .order_by(col(DisbursementOrder.created_at))
        )
    ).all()
    payments = await _payments(session, contract.contract_no)
    notes = await audit.notes(session, audit.PAYMENT, [p.id for p in payments])
    pledge = await _pledge_of(session, contract)
    return ContractDetail(
        summary=summary,
        fee=contract.fee,
        net_amount=contract.net_amount,
        created_at=contract.created_at.isoformat(),
        signed_at=_iso(contract.signed_at),
        last_due_date=contract.last_due_date.isoformat() if contract.last_due_date else None,
        schedule=events.schedule_rows(contract, items),
        payments=[_ops_payment(p, notes) for p in payments],
        disbursements=[order_view(o) for o in orders],
        collateral=await ops_collateral(session, pledge) if pledge is not None else None,
    )


def eod_run_view(run: EodRun) -> EodRunView:
    return EodRunView(
        business_date=run.business_date.isoformat(),
        status=run.status,
        contracts_processed=run.contracts_processed,
        status_changes=run.status_changes,
        started_at=run.started_at.isoformat(),
        finished_at=_iso(run.finished_at),
        note=run.note,
    )
