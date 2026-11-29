"""Grades, interest rates and instalments (design sections 6.6, 6.8 and 6.10).

Ported from the Java banker ``Pricing``. A rate is a percent per year; amounts are whole VND.
"""

from __future__ import annotations

from lendflow.core import money
from lendflow.core.faults import FaultKeys, faults
from lendflow.domains.banker.enums import Grade
from lendflow.domains.customer.enums import Product

SA_FIXED_RATE = 18.0
# Secured loans are 4 points cheaper than the personal-loan rate, never below this floor.
SECURED_RATE_FLOOR = 9.0
SECURED_DISCOUNT = 4.0

_MIN_SCORE: dict[Grade, int] = {Grade.A: 750, Grade.B: 700, Grade.C: 650, Grade.D: 600}
_PL_RATE: dict[Grade, float] = {Grade.A: 14.0, Grade.B: 16.0, Grade.C: 19.0, Grade.D: 23.0}


def grade_of(score: int) -> Grade:
    """A >= 750, B 700-749, C 650-699, D 600-649, E below 600."""
    strict = faults.enabled(FaultKeys.GRADE_BOUNDARY)
    for grade in (Grade.A, Grade.B, Grade.C, Grade.D):
        minimum = _MIN_SCORE[grade]
        if (score > minimum) if strict else (score >= minimum):
            return grade
    return Grade.E


def rate_for(product: str, grade: Grade) -> float | None:
    """None means "we do not lend at this grade" (grade E)."""
    if grade == Grade.E:
        return None
    if product == Product.SA:
        return SA_FIXED_RATE
    personal_loan_rate = _PL_RATE[grade]
    if product == Product.SL:
        discounted = personal_loan_rate - SECURED_DISCOUNT
        if faults.enabled(FaultKeys.SECURED_RATE_FLOOR):
            return discounted
        return max(discounted, SECURED_RATE_FLOOR)
    return personal_loan_rate


def instalment(principal: int, annual_rate: float, months: int) -> int:
    if faults.enabled(FaultKeys.EMI_ROUNDING):
        return money.instalment_rounded_down(principal, annual_rate, months)
    return money.instalment(principal, annual_rate, months)


def total_interest(principal: int, annual_rate: float, months: int) -> int:
    return money.total_interest(
        principal, annual_rate, months, instalment(principal, annual_rate, months)
    )


def dti(existing_monthly_debt: int, instalment_amount: int, monthly_income: int) -> float:
    """DTI in percent with one decimal: (existing debt + new instalment) / monthly income."""
    income = max(1, monthly_income)
    return round((existing_monthly_debt + instalment_amount) * 1000.0 / income) / 10.0


def rate_for_event(rate: float) -> float:
    """The rate-unit-mismatch fault sends 0.16 instead of 16.0 to the other apps."""
    return rate / 100.0 if faults.enabled(FaultKeys.RATE_UNIT_MISMATCH) else rate
