"""Customer-facing wording for the reason codes B and C put into events.

Ported from the Java ``ReasonText``. A banker or the system picks a code; the customer is shown
this fixed sentence, which must read the same to everyone and be translatable.
"""

from __future__ import annotations

_TEXT: dict[str, str] = {
    "AML_BLACKLIST": "We're unable to open an account for you at this time.",
    "DOCUMENTS_INVALID": "The documents you provided could not be verified.",
    "IDENTITY_MISMATCH": "We couldn't confirm your identity.",
    "OTHER": "Your application didn't meet our requirements.",
    "OVERDUE_EXISTING": "You have an overdue loan. Pay it before applying again.",
    "LOW_SCORE": "Your credit score doesn't meet our lending requirements at this time.",
    "DTI_TOO_HIGH": "Your monthly repayments would be more than 50% of your income.",
    "BANKER_DECLINED": "Your application didn't meet our lending criteria.",
    "COLLATERAL_REJECTED": "Your collateral didn't pass our appraisal.",
}


def text_for(reason_code: str | None) -> str:
    return _TEXT.get(reason_code or "", _TEXT["OTHER"])
