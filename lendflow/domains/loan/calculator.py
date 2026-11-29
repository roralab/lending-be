"""The numbers C works out, with the Test Lab switches that make them wrong on purpose.

Ported from the Java ``Calculator``.
"""

from __future__ import annotations

import math
from datetime import date

from lendflow.core import money
from lendflow.core.dates import add_months
from lendflow.core.faults import FaultKeys, faults
from lendflow.domains.loan import schedules
from lendflow.models.contract import Contract
from lendflow.models.schedule_item import ScheduleItem

# Late interest is 150% of the loan rate, charged daily on the overdue principal.
PENALTY_MULTIPLIER = 1.5
EARLY_SETTLEMENT_FEE_RATE = 3  # first 12 months
LATE_SETTLEMENT_FEE_RATE = 1  # afterwards
_DAYS_IN_YEAR = 365


def instalment(principal: int, annual_rate: float, months: int) -> int:
    if faults.enabled(FaultKeys.EMI_ROUNDING):
        return money.instalment_rounded_down(principal, annual_rate, months)
    return money.instalment(principal, annual_rate, months)


def debt_group(dpd: int) -> int:
    if faults.enabled(FaultKeys.DPD_GROUP_BOUNDARY):
        # The fault leaves DPD 10 in group 1 instead of moving it to group 2.
        return money.debt_group(max(0, dpd - 1))
    return money.debt_group(dpd)


def daily_penalty(overdue_principal: int, annual_rate: float) -> int:
    return math.floor(
        overdue_principal * annual_rate * PENALTY_MULTIPLIER / 100.0 / _DAYS_IN_YEAR + 0.5
    )


def accrued_interest(outstanding_principal: int, annual_rate: float, days: int) -> int:
    return math.floor(
        outstanding_principal * annual_rate / 100.0 / _DAYS_IN_YEAR * max(0, days) + 0.5
    )


def settlement_fee_rate(contract: Contract, today: date) -> int:
    if contract.disbursed_on is None:
        return LATE_SETTLEMENT_FEE_RATE
    return (
        EARLY_SETTLEMENT_FEE_RATE
        if today < add_months(contract.disbursed_on, 12)
        else LATE_SETTLEMENT_FEE_RATE
    )


def settlement_fee(outstanding_principal: int, fee_rate: int) -> int:
    return math.floor(outstanding_principal * fee_rate / 100.0 + 0.5)


def first_due_date(disbursed_on: date) -> date:
    return add_months(disbursed_on, 1, schedules.LATEST_DAY_OF_MONTH)


def build_schedule(contract: Contract, first_due: date) -> list[ScheduleItem]:
    return schedules.build(
        contract.contract_no,
        contract.principal,
        contract.rate,
        contract.term_months,
        first_due,
        contract.emi,
    )
