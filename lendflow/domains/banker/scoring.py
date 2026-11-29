"""The credit score of design section 6.6: 300-850 from a fixed set of factors.

The same data always gives the same score. A test persona carries its own score, which keeps the
expected results in the test data exact. Ported from the Java banker ``Scoring``. A credit profile
(the feedback loop fed by C) is optional and absent until loans exist.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from lendflow.domains.banker import personas
from lendflow.models.banker_application import BankerApplication

_MIN_SCORE = 300
_MAX_SCORE = 850
_BASE = 500


@dataclass(frozen=True, slots=True)
class Result:
    score: int
    breakdown: list[dict[str, Any]]


def _row(code: str, points: int, note: str) -> dict[str, Any]:
    return {"code": code, "points": points, "note": note}


def _clamp(score: int) -> int:
    return max(_MIN_SCORE, min(_MAX_SCORE, score))


def score(application: BankerApplication, profile: Any | None = None) -> Result:
    persona = personas.by_key(application.persona)
    if persona is not None:
        value = _clamp(persona.credit_score)
        rows = [_row("PERSONA", value, f"Score fixed by test persona {persona.key}")]
        if profile is not None and getattr(profile, "has_overdue", False):
            rows.append(_row("REPAYMENT_HISTORY", 0, "An overdue loan is in the credit history"))
        return Result(value, rows)

    total = _BASE
    rows = [_row("BASE", _BASE, "Starting score")]

    income_points = min(120, application.monthly_income // 1_000_000 * 5)
    total += income_points
    rows.append(_row("INCOME", income_points, f"Monthly income {application.monthly_income} VND"))

    employment_points = {"SALARIED": 40, "SELF_EMPLOYED": 20}.get(
        str(application.employment_type), 0
    )
    total += employment_points
    rows.append(
        _row("EMPLOYMENT", employment_points, f"Employment type {application.employment_type}")
    )

    debt_ratio = (
        1.0
        if application.monthly_income == 0
        else application.existing_monthly_debt / application.monthly_income
    )
    debt_points = (
        60 if debt_ratio < 0.10 else 30 if debt_ratio < 0.30 else 0 if debt_ratio < 0.50 else -40
    )
    total += debt_points
    rows.append(
        _row("EXISTING_DEBT", debt_points, f"Existing debt is {debt_ratio * 100:.0f}% of income")
    )

    history_points = 0
    history_note = "No loan history in the bank"
    if profile is not None:
        history_points = min(60, getattr(profile, "settled_on_time", 0) * 15)
        if getattr(profile, "has_overdue", False):
            history_points -= 100
        elif getattr(profile, "max_dpd", 0) > 30:
            history_points -= 60
        history_note = (
            f"Settled on time: {getattr(profile, 'settled_on_time', 0)}, "
            f"highest DPD: {getattr(profile, 'max_dpd', 0)}"
        )
    total += history_points
    rows.append(_row("REPAYMENT_HISTORY", history_points, history_note))

    age_points = 10
    rows.append(_row("AGE", age_points, "Age unknown"))
    total += age_points

    return Result(_clamp(total), rows)
