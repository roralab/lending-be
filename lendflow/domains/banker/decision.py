"""The automatic decision table of design section 6.6, applied in order.

The first rule that matches wins. A secured loan is never approved automatically (design section
6.10). Ported from the Java banker ``DecisionEngine``.
"""

from __future__ import annotations

from dataclasses import dataclass

from lendflow.domains.banker.enums import AutoOutcome, Grade
from lendflow.domains.customer.enums import Product

AUTO_APPROVE_MAX_AMOUNT = 50_000_000
AUTO_APPROVE_MAX_DTI = 40.0
MAX_DTI = 50.0


@dataclass(frozen=True, slots=True)
class Outcome:
    outcome: AutoOutcome
    reason_codes: list[str]


def decide(product: str, amount: int, grade: Grade, dti: float, has_overdue: bool) -> Outcome:
    # R1: an overdue loan anywhere in the bank.
    if has_overdue:
        return Outcome(AutoOutcome.AUTO_REJECTED, ["OVERDUE_EXISTING"])
    # R2: grade E.
    if grade == Grade.E:
        return Outcome(AutoOutcome.AUTO_REJECTED, ["LOW_SCORE"])
    # R3: debt-to-income above 50%.
    if dti > MAX_DTI:
        return Outcome(AutoOutcome.AUTO_REJECTED, ["DTI_TOO_HIGH"])
    # R4: small unsecured loan, good grade, comfortable DTI.
    good_grade = grade in (Grade.A, Grade.B)
    if (
        product != Product.SL
        and good_grade
        and dti <= AUTO_APPROVE_MAX_DTI
        and amount <= AUTO_APPROVE_MAX_AMOUNT
    ):
        return Outcome(AutoOutcome.AUTO_APPROVED, [])
    # R5: everything else goes to a credit officer, with the flags that sent it there.
    flags: list[str] = []
    if dti > AUTO_APPROVE_MAX_DTI:
        flags.append("DTI_40_50")
    if grade in (Grade.C, Grade.D):
        flags.append("GRADE_C_D")
    if amount > AUTO_APPROVE_MAX_AMOUNT:
        flags.append("AMOUNT_OVER_50M")
    if product == Product.SL:
        flags.append("SECURED")
    return Outcome(AutoOutcome.MANUAL_REVIEW, flags)
