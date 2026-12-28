"""The repayment maths of design sections 6.8 and 6.9 — pure functions over schedule rows.

Equal instalments on a reducing balance, the allocation order of a payment (late charges, then
overdue interest and principal, then the instalments to come), and the balances the views report.
Ported from the Java ``Schedules``.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any

from lendflow.core.dates import add_months
from lendflow.models.contract import Contract
from lendflow.models.schedule_item import ScheduleItem

# Repayment dates never fall after the 28th of a month.
LATEST_DAY_OF_MONTH = 28


def build(
    contract_no: str,
    principal: int,
    annual_rate: float,
    months: int,
    first_due_date: date,
    instalment: int,
) -> list[ScheduleItem]:
    monthly = annual_rate / 100.0 / 12.0
    items: list[ScheduleItem] = []
    balance = principal
    for no in range(1, months + 1):
        interest = math.floor(balance * monthly + 0.5)
        principal_part = instalment - interest
        if no == months or principal_part > balance:
            principal_part = balance
        items.append(
            ScheduleItem(
                contract_no=contract_no,
                no=no,
                due_date=add_months(first_due_date, no - 1, LATEST_DAY_OF_MONTH),
                principal=principal_part,
                interest=interest,
            )
        )
        balance -= principal_part
    return items


def outstanding_principal(items: list[ScheduleItem]) -> int:
    return sum(item.unpaid_principal() for item in items)


def overdue_items(items: list[ScheduleItem], today: date) -> list[ScheduleItem]:
    return [item for item in items if item.due_date < today and item.unpaid() > 0]


def overdue_interest(items: list[ScheduleItem], today: date) -> int:
    return sum(item.unpaid_interest() for item in overdue_items(items, today))


def overdue_principal(items: list[ScheduleItem], today: date) -> int:
    return sum(item.unpaid_principal() for item in overdue_items(items, today))


def next_unpaid(items: list[ScheduleItem], today: date) -> ScheduleItem | None:
    for item in items:
        if item.unpaid() > 0 and item.due_date >= today:
            return item
    return None


def first_overdue(items: list[ScheduleItem], today: date) -> ScheduleItem | None:
    overdue = overdue_items(items, today)
    return overdue[0] if overdue else None


def total_outstanding(items: list[ScheduleItem], today: date, penalty_outstanding: int) -> int:
    nxt = next_unpaid(items, today)
    interest_due = sum(
        item.unpaid_interest()
        for item in items
        if item.unpaid() > 0 and (item.due_date < today or (nxt is not None and item.no <= nxt.no))
    )
    return outstanding_principal(items) + interest_due + penalty_outstanding


def drop_later_interest(items: list[ScheduleItem], today: date) -> None:
    """Paying the whole amount due today ends the loan, so the months after the next instalment
    never happen and their interest is not charged. The counterpart of ``total_outstanding``.
    """
    nxt = next_unpaid(items, today)
    for item in items:
        if nxt is not None and item.no > nxt.no:
            item.interest = item.paid_interest


def overdue_amount(items: list[ScheduleItem], today: date, penalty_outstanding: int) -> int:
    return sum(item.unpaid() for item in overdue_items(items, today)) + penalty_outstanding


def last_due_date(items: list[ScheduleItem], today: date, fallback: date) -> date:
    due = [item.due_date for item in items if item.due_date < today]
    return due[-1] if due else fallback


def allocate(
    contract: Contract, items: list[ScheduleItem], amount: int, today: date
) -> dict[str, Any]:
    """Allocate ``amount`` in the order of 6.9; mutates the items and the contract."""
    remaining = amount
    penalty_due = contract.penalty_outstanding()
    penalty = min(remaining, penalty_due)
    remaining -= penalty
    contract.penalty_paid += penalty

    overdue = overdue_items(items, today)
    overdue_interest_paid = 0
    for item in overdue:
        take = min(remaining, item.unpaid_interest())
        item.paid_interest += take
        overdue_interest_paid += take
        remaining -= take
    overdue_principal_paid = 0
    for item in overdue:
        take = min(remaining, item.unpaid_principal())
        item.paid_principal += take
        overdue_principal_paid += take
        remaining -= take

    interest_paid = 0
    principal_paid = 0
    for item in items:
        if remaining <= 0:
            break
        if item.due_date < today or item.unpaid() <= 0:
            continue
        take_interest = min(remaining, item.unpaid_interest())
        item.paid_interest += take_interest
        interest_paid += take_interest
        remaining -= take_interest
        take_principal = min(remaining, item.unpaid_principal())
        item.paid_principal += take_principal
        principal_paid += take_principal
        remaining -= take_principal

    return {
        "penalty": penalty,
        "overdueInterest": overdue_interest_paid,
        "overduePrincipal": overdue_principal_paid,
        "interest": interest_paid,
        "principal": principal_paid,
        "fee": None,
    }
