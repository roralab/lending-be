"""Enumerations of the customer domain (design sections 6 and 7).

String enums whose members equal their wire values, so they compare and serialize as the plain
strings the frontend expects. Ported from the Java ``domain`` package.
"""

from __future__ import annotations

from enum import StrEnum


class OnboardingStatus(StrEnum):
    """Design section 7.1."""

    REGISTERED = "REGISTERED"
    PHONE_VERIFIED = "PHONE_VERIFIED"
    EKYC_LOCKED = "EKYC_LOCKED"
    EKYC_PASSED = "EKYC_PASSED"
    UNDER_REVIEW = "UNDER_REVIEW"
    INFO_REQUESTED = "INFO_REQUESTED"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"


class OtpPurpose(StrEnum):
    REGISTER = "REGISTER"
    SIGN = "SIGN"


class EmploymentType(StrEnum):
    SALARIED = "SALARIED"
    SELF_EMPLOYED = "SELF_EMPLOYED"
    OTHER = "OTHER"


class Product(StrEnum):
    PL = "PL"
    SA = "SA"
    SL = "SL"


class CollateralType(StrEnum):
    PROPERTY = "PROPERTY"
    CAR = "CAR"
