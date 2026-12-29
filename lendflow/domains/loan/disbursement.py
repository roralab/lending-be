"""Disbursement under maker-checker control (design sections 6.8 and 7.3, event 11).

Ported from the Java ``DisbursementService``. The checker can never be the maker; a secured loan
needs its collateral pledged first (see ``pledges``).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import businessdate
from lendflow.core.errors import ApiException
from lendflow.core.faults import FaultKeys, faults
from lendflow.core.ids import next_id
from lendflow.domains.loan import calculator, contracts, events
from lendflow.domains.loan.enums import ContractStatus, OrderStatus, PledgeStatus
from lendflow.models.collateral_pledge import CollateralPledge
from lendflow.models.contract import Contract
from lendflow.models.disbursement import DisbursementOrder
from lendflow.models.schedule_item import ScheduleItem

log = logging.getLogger(__name__)


async def pending(session: AsyncSession) -> list[DisbursementOrder]:
    rows = (
        await session.exec(
            select(DisbursementOrder)
            .where(DisbursementOrder.status == OrderStatus.PENDING)
            .order_by(col(DisbursementOrder.created_at))
        )
    ).all()
    return list(rows)


async def _require_collateral_pledged(session: AsyncSession, contract: Contract) -> None:
    if contract.collateral_id is None or faults.enabled(FaultKeys.DISBURSE_BEFORE_PLEDGE):
        return
    pledge = await session.get(CollateralPledge, contract.collateral_id)
    if pledge is None or pledge.status != PledgeStatus.PLEDGED:
        raise ApiException(
            409,
            "COLLATERAL_NOT_PLEDGED",
            "Register the collateral before disbursement.",
            details={"collateralStatus": pledge.status if pledge else "UNKNOWN"},
        )


async def create(
    session: AsyncSession, contract_no: str, note: str | None, maker: str
) -> DisbursementOrder:
    contract = await contracts.require(session, contract_no)
    if contract.status != ContractStatus.SIGNED:
        raise ApiException.invalid_transition(contract.status)
    pending_existing = (
        await session.exec(
            select(DisbursementOrder)
            .where(DisbursementOrder.contract_no == contract_no)
            .where(DisbursementOrder.status == OrderStatus.PENDING)
        )
    ).first()
    if pending_existing is not None:
        raise ApiException(
            409, "ORDER_ALREADY_PENDING", "A disbursement order is already waiting for a checker."
        )
    await _require_collateral_pledged(session, contract)

    order = DisbursementOrder(
        id=await next_id(session, "DSB"),
        contract_no=contract_no,
        maker=maker,
        amount=contract.net_amount,
        note=note,
        created_at=datetime.now(UTC),
    )
    session.add(order)
    contract.status = ContractStatus.PENDING_DISBURSEMENT
    session.add(contract)
    await events.status_changed(
        session,
        contract,
        await contracts.schedule_of(session, contract_no),
        "DISBURSEMENT_REQUESTED",
        None,
    )
    await session.commit()
    log.info(
        "disbursement order created id=%s contractNo=%s maker=%s", order.id, contract_no, maker
    )
    return order


async def approve(session: AsyncSession, order_id: str, checker: str) -> DisbursementOrder:
    order = await _require_order(session, order_id)
    if order.status != OrderStatus.PENDING:
        raise ApiException.invalid_transition(order.status)
    if order.maker == checker and not faults.enabled(FaultKeys.MAKER_CHECKER_SAME):
        raise ApiException(
            409, "MAKER_CHECKER_SAME", "The checker cannot be the person who created the order."
        )
    contract = await contracts.require(session, order.contract_no)
    if contract.status != ContractStatus.PENDING_DISBURSEMENT:
        raise ApiException.invalid_transition(contract.status)
    if contract.disbursed_on is not None:
        raise ApiException(409, "ALREADY_DISBURSED", "This loan has already been disbursed.")
    await _require_collateral_pledged(session, contract)

    today = businessdate.today()
    order.status = OrderStatus.APPROVED
    order.checker = checker
    order.decided_at = datetime.now(UTC)
    order.transaction_ref = f"TXN-{today.isoformat().replace('-', '')}-{order.id[-6:]}"
    session.add(order)

    contract.disbursed_on = today
    contract.first_due_date = calculator.first_due_date(today)
    contract.last_due_date = today
    contract.status = ContractStatus.ACTIVE
    session.add(contract)

    await session.exec(
        delete(ScheduleItem).where(col(ScheduleItem.contract_no) == contract.contract_no)
    )
    schedule = calculator.build_schedule(contract, contract.first_due_date)
    session.add_all(schedule)

    await events.disbursed(session, contract, schedule, order)
    await session.commit()
    log.info(
        "loan disbursed contractNo=%s maker=%s checker=%s",
        contract.contract_no,
        order.maker,
        checker,
    )
    return order


async def reject(
    session: AsyncSession, order_id: str, reason: str | None, checker: str
) -> DisbursementOrder:
    order = await _require_order(session, order_id)
    if order.status != OrderStatus.PENDING:
        raise ApiException.invalid_transition(order.status)
    if reason is None or len(reason.strip()) < 5:
        raise ApiException.validation({"reason": "Write why the order is refused."})
    order.status = OrderStatus.REJECTED
    order.checker = checker
    order.decided_at = datetime.now(UTC)
    order.reject_reason = reason.strip()
    session.add(order)
    contract = await contracts.require(session, order.contract_no)
    contract.status = ContractStatus.SIGNED
    session.add(contract)
    await events.status_changed(
        session,
        contract,
        await contracts.schedule_of(session, contract.contract_no),
        "DISBURSEMENT_REJECTED",
        None,
    )
    await session.commit()
    log.info(
        "disbursement rejected id=%s contractNo=%s by=%s", order.id, order.contract_no, checker
    )
    return order


async def _require_order(session: AsyncSession, order_id: str) -> DisbursementOrder:
    order = await session.get(DisbursementOrder, order_id)
    if order is None:
        raise ApiException.not_found("Disbursement order")
    return order
