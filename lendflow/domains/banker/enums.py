"""Banker-domain enumerations (design sections 6.6, 6.7, 7.2)."""

from __future__ import annotations

from enum import StrEnum


class Grade(StrEnum):
    A = "A"
    B = "B"
    C = "C"
    D = "D"
    E = "E"


class AutoOutcome(StrEnum):
    AUTO_APPROVED = "AUTO_APPROVED"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    AUTO_REJECTED = "AUTO_REJECTED"


class ApplicationStatus(StrEnum):
    SUBMITTED = "SUBMITTED"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    ESCALATED = "ESCALATED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    COUNTER_OFFERED = "COUNTER_OFFERED"
    WITHDRAWN = "WITHDRAWN"
    CANCELLED = "CANCELLED"


class AuthorityLevel(StrEnum):
    SYSTEM = "SYSTEM"
    OFFICER = "OFFICER"
    MANAGER = "MANAGER"
