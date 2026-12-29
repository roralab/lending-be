"""App A's own copy of the business rules it enforces (design sections 6.1-6.5, 6.10).

B and C re-implement the rules they own; only the wording in the message catalog is shared. Ported
from the Java ``Rules`` class. Amounts are whole VND; an interest rate is a percent per year.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from lendflow.core.formatting import vnd
from lendflow.core.messages import msg
from lendflow.domains.customer.enums import CollateralType, DocType, EmploymentType, Product

PHONE = re.compile(r"^0(3|5|7|8|9)\d{8}$")
EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")
PASSWORD = re.compile(r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).{8,32}$")
ID_NUMBER = re.compile(r"^\d{12}$")
OTP_CODE = re.compile(r"^\d{6}$")

# 6.1 Registration and OTP
OTP_LENGTH = 6
OTP_VALIDITY_SECONDS = 120
OTP_RESEND_AFTER_SECONDS = 60
OTP_MAX_RESENDS_PER_15_MIN = 3
OTP_MAX_WRONG_ATTEMPTS = 5
OTP_LOCK_MINUTES = 30

# How long an unsent loan draft is kept, counted in business days from its last change.
DRAFT_KEPT_DAYS = 30

# 6.2 eKYC
IMAGE_TYPES = ("image/jpeg", "image/png")
IMAGE_MAX_BYTES = 5 * 1024 * 1024
IMAGE_MIN_WIDTH = 800
IMAGE_MIN_HEIGHT = 500
FACE_FAIL_BELOW = 60
FACE_REVIEW_BELOW = 80
MAX_FACE_FAILURES_PER_DAY = 3
OCR_FAILURES_BEFORE_MANUAL = 2
MIN_AGE = 20
MAX_AGE = 60

# 6.3 Onboarding documents
DOC_TYPES = ("image/jpeg", "image/png", "application/pdf")
DOC_MAX_BYTES = 10 * 1024 * 1024
DOC_MAX_FILES_PER_TYPE = 5
# The longest file name kept, so the object key built from it stays inside its column.
DOC_MAX_FILE_NAME = 120


@dataclass(frozen=True, slots=True)
class ProductRule:
    min_amount: int
    max_amount: int
    step: int
    min_term: int
    max_term: int


PRODUCTS: dict[Product, ProductRule] = {
    Product.PL: ProductRule(10_000_000, 500_000_000, 1_000_000, 6, 60),
    Product.SA: ProductRule(2_000_000, 50_000_000, 500_000, 1, 6),
    Product.SL: ProductRule(100_000_000, 5_000_000_000, 10_000_000, 12, 240),
}

PL_MIN_INCOME = 8_000_000
SA_MAX_SALARY_MONTHS = 2
MAX_ACTIVE_LOANS = 2


@dataclass(frozen=True, slots=True)
class CollateralRule:
    max_ltv: int
    max_term: int
    validity_months: int
    documents: tuple[str, ...]
    max_age_years: int | None


COLLATERAL: dict[CollateralType, CollateralRule] = {
    CollateralType.PROPERTY: CollateralRule(
        70, 240, 6, ("LAND_USE_CERTIFICATE", "PROPERTY_PHOTOS"), None
    ),
    CollateralType.CAR: CollateralRule(
        60, 84, 3, ("VEHICLE_REGISTRATION", "VEHICLE_PHOTOS", "VEHICLE_INSURANCE"), 10
    ),
}

LOAN_PURPOSES = (
    "Home improvement",
    "Education",
    "Medical expenses",
    "Travel",
    "Buying a vehicle",
    "Business",
    "Debt consolidation",
    "Other",
)


def required_onboarding_docs(profile: dict | None) -> list[DocType]:
    """Which onboarding documents this profile has to provide (design section 6.3)."""
    required = [DocType.INCOME_PROOF]
    if profile and profile.get("employmentType") == EmploymentType.SALARIED:
        required.append(DocType.EMPLOYMENT_CONTRACT)
    if profile and not profile.get("currentAddressSameAsId", True):
        required.append(DocType.RESIDENCE_CONFIRMATION)
    return required


def validate_phone(value: str | None) -> str | None:
    phone = (value or "").strip()
    if not phone:
        return msg("PHONE_REQUIRED")
    return None if PHONE.match(phone) else msg("PHONE_INVALID")


def validate_email(value: str | None) -> str | None:
    email = (value or "").strip()
    if not email:
        return msg("EMAIL_REQUIRED")
    return None if EMAIL.match(email) else msg("EMAIL_INVALID")


def validate_password(value: str | None) -> str | None:
    if not value:
        return msg("PASSWORD_REQUIRED")
    return None if PASSWORD.match(value) else msg("PASSWORD_WEAK")


def validate_amount(product: Product, amount: int | None) -> str | None:
    rule = PRODUCTS[product]
    if amount is None:
        return msg("AMOUNT_REQUIRED")
    if amount < rule.min_amount or amount > rule.max_amount:
        return msg("AMOUNT_RANGE", min=vnd(rule.min_amount), max=vnd(rule.max_amount))
    if amount % rule.step != 0:
        return msg("AMOUNT_STEP", step=vnd(rule.step))
    return None


def term_range(product: Product, collateral_type: CollateralType | None) -> tuple[int, int]:
    rule = PRODUCTS[product]
    if product == Product.SL and collateral_type is not None:
        return (rule.min_term, COLLATERAL[collateral_type].max_term)
    return (rule.min_term, rule.max_term)


def validate_term(
    product: Product, term: int | None, collateral_type: CollateralType | None
) -> str | None:
    if term is None:
        return msg("TERM_REQUIRED")
    low, high = term_range(product, collateral_type)
    if term < low or term > high:
        return msg("TERM_RANGE", min=low, max=high)
    return None


def car_too_old(manufacture_year: int | None, this_year: int) -> bool:
    """More than ten years old is refused; exactly ten years is accepted (R-COL-9)."""
    limit = COLLATERAL[CollateralType.CAR].max_age_years
    return (
        limit is not None and manufacture_year is not None and this_year - manufacture_year > limit
    )


def product_eligibility(
    product: Product, employment_type: EmploymentType | None, monthly_income: int | None
) -> str | None:
    """Product eligibility from the verified profile (design section 6.5)."""
    if employment_type is None or monthly_income is None:
        return None
    if product == Product.PL and monthly_income < PL_MIN_INCOME:
        return msg("INCOME_TOO_LOW")
    if product == Product.SA and employment_type != EmploymentType.SALARIED:
        return msg("SA_SALARIED_ONLY")
    return None
