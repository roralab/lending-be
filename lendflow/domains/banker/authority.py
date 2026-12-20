"""Approval limits (design section 6.7).

A credit officer may approve up to 300,000,000 at grade A, B or C; a credit manager up to
5,000,000,000 at any grade and is the only one who can overturn an automatic refusal. Ported from
the Java ``Authority``.
"""

from __future__ import annotations

from lendflow.core.security import Roles
from lendflow.domains.banker.enums import AuthorityLevel, Grade

OFFICER_LIMIT = 300_000_000
MANAGER_LIMIT = 5_000_000_000

# R1 (an overdue loan) can never be overridden; the rest may, by a manager.
_NON_OVERRIDABLE = frozenset({"OVERDUE_EXISTING"})


def _is_manager(roles: list[str]) -> bool:
    return Roles.CREDIT_MANAGER in roles or Roles.ADMIN in roles


def can_decide(roles: list[str], amount: int, grade: str | None) -> bool:
    if _is_manager(roles):
        return amount <= MANAGER_LIMIT
    if Roles.CREDIT_OFFICER in roles:
        return amount <= OFFICER_LIMIT and grade in (Grade.A, Grade.B, Grade.C)
    return False


def requires_manager(amount: int, grade: str | None) -> bool:
    """True when a credit officer may do nothing with the case but escalate it."""
    return not can_decide([Roles.CREDIT_OFFICER], amount, grade)


def may_act_on_escalated(roles: list[str]) -> bool:
    return _is_manager(roles)


def level_of(roles: list[str]) -> str:
    return AuthorityLevel.MANAGER if _is_manager(roles) else AuthorityLevel.OFFICER


def can_override(roles: list[str], reason_codes: list[str]) -> bool:
    if not _is_manager(roles):
        return False
    return not any(code in _NON_OVERRIDABLE for code in reason_codes)
