"""The end-of-day job (design section 6.9).

Runs for every new business date: expire unsigned contracts, charge late interest, recount days
past due, move the debt group, and send a reminder three days before an instalment is due. Ported
from the Java ``EodService``.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import businessdate
from lendflow.core.dates import days_between
from lendflow.domains.loan import calculator, contracts, events, schedules
from lendflow.domains.loan.enums import ContractStatus
from lendflow.models.contract import Contract
from lendflow.models.credit_history import CreditHistory
from lendflow.models.disbursement import EodRun
from lendflow.models.schedule_item import ScheduleItem

log = logging.getLogger(__name__)

_REMINDER_DAYS_BEFORE = 3
_PROCESSED_STATUSES = (
    ContractStatus.PENDING_SIGNATURE,
    ContractStatus.ACTIVE,
    ContractStatus.OVERDUE,
)


async def run(session: AsyncSession, for_date: date | None = None) -> EodRun:
    """Run it now and commit, for one date on its own."""
    eod = await process(session, for_date or businessdate.today())
    await session.commit()
    return eod


async def process(session: AsyncSession, today: date) -> EodRun:
    """The work of one business date, inside the caller's transaction."""
    eod = EodRun(business_date=today, started_at=datetime.now(UTC))
    session.add(eod)
    await session.flush()

    rows = (
        await session.exec(
            select(Contract)
            .where(col(Contract.status).in_([s.value for s in _PROCESSED_STATUSES]))
            .order_by(col(Contract.contract_no))
        )
    ).all()
    processed = 0
    changes = 0
    for contract in rows:
        processed += 1
        changes += await _process(session, contract, today)

    eod.contracts_processed = processed
    eod.status_changes = changes
    eod.status = "COMPLETED"
    eod.finished_at = datetime.now(UTC)
    session.add(eod)
    log.info("end of day %s finished: %d contracts, %d changes", today, processed, changes)
    return eod


async def _process(session: AsyncSession, contract: Contract, today: date) -> int:
    if contract.status == ContractStatus.PENDING_SIGNATURE:
        if contract.sign_deadline < today:
            contract.status = ContractStatus.EXPIRED
            session.add(contract)
            items = await contracts.schedule_of(session, contract.contract_no)
            await events.status_changed(session, contract, items, "SIGN_DEADLINE_PASSED", None)
            return 1
        return 0

    items = await contracts.schedule_of(session, contract.contract_no)
    previous_status = contract.status
    previous_group = contract.debt_group
    previous_dpd = contract.dpd

    overdue_prin = schedules.overdue_principal(items, today)
    if overdue_prin > 0:
        contract.penalty_accrued += calculator.daily_penalty(overdue_prin, contract.rate)
    overdue = schedules.overdue_items(items, today)
    contract.dpd = 0 if not overdue else days_between(overdue[0].due_date, today)
    contract.debt_group = calculator.debt_group(contract.dpd)
    contract.status = ContractStatus.OVERDUE if contract.dpd > 0 else ContractStatus.ACTIVE
    contract.last_due_date = schedules.last_due_date(items, today, contract.disbursed_on or today)
    session.add(contract)
    if contract.dpd > 0:
        await _remember_worst(session, contract)

    reminder = _reminder_for(items, today)
    changed = (
        contract.status != previous_status
        or contract.debt_group != previous_group
        or contract.dpd != previous_dpd
    )
    if changed or reminder is not None:
        reason = (
            "STATUS_CHANGED"
            if contract.status != previous_status
            else "DEBT_GROUP_CHANGED"
            if contract.debt_group != previous_group
            else "EOD"
        )
        await events.status_changed(session, contract, items, reason, reminder)
    return 1 if changed else 0


async def _remember_worst(session: AsyncSession, contract: Contract) -> None:
    history = await session.get(CreditHistory, contract.contract_no)
    if history is None:
        history = CreditHistory(contract_no=contract.contract_no, customer_id=contract.customer_id)
    history.max_dpd = max(history.max_dpd, contract.dpd)
    session.add(history)


def _reminder_for(items: list[ScheduleItem], today: date) -> dict[str, Any] | None:
    for item in items:
        if item.unpaid() > 0 and days_between(today, item.due_date) == _REMINDER_DAYS_BEFORE:
            return {"no": item.no, "amount": item.unpaid(), "dueDate": item.due_date.isoformat()}
    return None


async def recent_runs(session: AsyncSession) -> list[EodRun]:
    rows = (await session.exec(select(EodRun).order_by(col(EodRun.id).desc()).limit(20))).all()
    return list(rows)
