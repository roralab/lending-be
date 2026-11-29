"""An indicative price A shows while the customer waits (design section 8.2).

The grade comes from the data B already has: a test persona's fixed score, or an indicative score
from the customer's own figures (the same input always gives the same score). Ported from the Java
banker ``InternalController#quote``; runs in-process here rather than over HTTP.
"""

from __future__ import annotations

from typing import Any

from lendflow.core import money
from lendflow.domains.banker import personas, pricing
from lendflow.domains.banker.enums import Grade


def _indicative_score(monthly_income: int) -> int:
    return 560 + min(120, monthly_income // 1_000_000 * 5)


def quote(
    product: str, amount: int, term_months: int, monthly_income: int, persona_key: str | None
) -> dict[str, Any]:
    persona = personas.by_key(persona_key)
    score = persona.credit_score if persona is not None else _indicative_score(monthly_income)
    grade = pricing.grade_of(score)
    # Grade E is not lent to; quote at grade D so the customer still sees an estimate (the decision
    # table refuses it later). Grade D always has a rate for every product, so this is non-null.
    rate = (
        pricing.rate_for(product, grade)
        or pricing.rate_for(product, Grade.D)
        or pricing.SA_FIXED_RATE
    )
    instalment = pricing.instalment(amount, rate, term_months)
    total_interest = pricing.total_interest(amount, rate, term_months)
    fee = money.disbursement_fee(amount)
    return {
        "rate": rate,
        "emi": instalment,
        "totalInterest": total_interest,
        "totalPayable": amount + total_interest,
        "fee": fee,
        "netAmount": amount - fee,
        "indicativeGrade": grade.value,
    }
