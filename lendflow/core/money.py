"""Money maths on whole VND.

Ported from the Java `platform-common` `Money` class. Rounding rules come from design section 6.8.
All amounts are whole VND represented as `int`; no floating-point money is ever stored or returned.
"""

from __future__ import annotations

import math


def instalment(principal: int, annual_rate_percent: float, months: int) -> int:
    """Equal instalment on a reducing balance.

    ``P * r / (1 - (1 + r)^-n)`` with ``r = annual rate / 12``, rounded UP to the next 1,000 VND.
    """
    r = annual_rate_percent / 100.0 / 12.0
    raw = principal / months if r == 0 else principal * r / (1 - math.pow(1 + r, -months))
    return round_up_to(raw, 1_000)


def total_interest(
    principal: int, annual_rate_percent: float, months: int, instalment_amount: int
) -> int:
    """Total interest over the whole reducing-balance schedule, given the instalment.

    Interest each month is round-half-up of the balance times the monthly rate (matching Java's
    ``Math.round``); the final month clears whatever principal remains.
    """
    monthly = annual_rate_percent / 100.0 / 12.0
    balance = principal
    interest_total = 0
    for i in range(1, months + 1):
        interest = math.floor(balance * monthly + 0.5)
        principal_part = balance if i == months else min(instalment_amount - interest, balance)
        interest_total += interest
        balance -= principal_part
    return interest_total


def instalment_rounded_down(principal: int, annual_rate_percent: float, months: int) -> int:
    """Variant used by the ``emi-rounding`` fault, which rounds DOWN instead."""
    r = annual_rate_percent / 100.0 / 12.0
    raw = principal / months if r == 0 else principal * r / (1 - math.pow(1 + r, -months))
    return math.floor(raw / 1_000) * 1_000


def round_up_to(value: float, step: int) -> int:
    return math.ceil(value / step) * step


def round_down_to(value: float, step: int) -> int:
    return math.floor(value / step) * step


def disbursement_fee(amount: int) -> int:
    """Disbursement fee: 1% of the amount, at least 200,000 VND.

    Uses round-half-up to match Java's ``Math.round`` (``floor(x + 0.5)``), not Python's
    banker's rounding, so fees are identical to the original service to the VND.
    """
    return max(math.floor(amount * 0.01 + 0.5), 200_000)


def debt_group(dpd: int) -> int:
    """Debt group from days past due (design section 6.9)."""
    if dpd <= 9:
        return 1
    if dpd <= 90:
        return 2
    if dpd <= 180:
        return 3
    if dpd <= 360:
        return 4
    return 5
