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


class Priority(StrEnum):
    GREEN = "GREEN"
    YELLOW = "YELLOW"
    RED = "RED"


class CaseStatus(StrEnum):
    PENDING = "PENDING"
    INFO_REQUESTED = "INFO_REQUESTED"
    DECIDED = "DECIDED"


class DocReviewVerdict(StrEnum):
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


class AppraisalStatus(StrEnum):
    UNDER_APPRAISAL = "UNDER_APPRAISAL"
    APPRAISED = "APPRAISED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
