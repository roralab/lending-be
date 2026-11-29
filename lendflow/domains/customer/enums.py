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


class Ownership(StrEnum):
    SOLE = "SOLE"
    JOINT_SPOUSE = "JOINT_SPOUSE"


class ApplicationStatus(StrEnum):
    """A's copy of the loan application status owned by B (design section 7.2)."""

    SUBMITTED = "SUBMITTED"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    ESCALATED = "ESCALATED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    COUNTER_OFFERED = "COUNTER_OFFERED"
    WITHDRAWN = "WITHDRAWN"
    CANCELLED = "CANCELLED"


class CollateralStatus(StrEnum):
    """Design section 7.4."""

    DECLARED = "DECLARED"
    UNDER_APPRAISAL = "UNDER_APPRAISAL"
    APPRAISED = "APPRAISED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    PLEDGED = "PLEDGED"
    RELEASED = "RELEASED"


class ScanStatus(StrEnum):
    """What the simulated malware scan made of an uploaded file."""

    PENDING = "PENDING"
    CLEAN = "CLEAN"
    INFECTED = "INFECTED"


class DocType(StrEnum):
    """Onboarding documents (section 6.3) and collateral documents (section 6.10)."""

    INCOME_PROOF = "INCOME_PROOF"
    EMPLOYMENT_CONTRACT = "EMPLOYMENT_CONTRACT"
    RESIDENCE_CONFIRMATION = "RESIDENCE_CONFIRMATION"
    LAND_USE_CERTIFICATE = "LAND_USE_CERTIFICATE"
    PROPERTY_PHOTOS = "PROPERTY_PHOTOS"
    VEHICLE_REGISTRATION = "VEHICLE_REGISTRATION"
    VEHICLE_PHOTOS = "VEHICLE_PHOTOS"
    VEHICLE_INSURANCE = "VEHICLE_INSURANCE"
    SPOUSE_CONSENT = "SPOUSE_CONSENT"

    @property
    def is_collateral_document(self) -> bool:
        return self not in _ONBOARDING_DOCS

    def label(self) -> str:
        """The wording used in the "Upload {doc}." message."""
        return _DOC_LABELS[self]

    def label_in_sentence(self) -> str:
        """Same wording with a lower-case first letter, for use mid-sentence."""
        label = self.label()
        return label[0].lower() + label[1:]


_ONBOARDING_DOCS: frozenset[DocType] = frozenset(
    {DocType.INCOME_PROOF, DocType.EMPLOYMENT_CONTRACT, DocType.RESIDENCE_CONFIRMATION}
)

ONBOARDING_DOC_TYPES: tuple[DocType, ...] = (
    DocType.INCOME_PROOF,
    DocType.EMPLOYMENT_CONTRACT,
    DocType.RESIDENCE_CONFIRMATION,
)

_DOC_LABELS: dict[DocType, str] = {
    DocType.INCOME_PROOF: "Proof of income (3 months of payslips or bank statements)",
    DocType.EMPLOYMENT_CONTRACT: "Employment contract",
    DocType.RESIDENCE_CONFIRMATION: "Proof of current address",
    DocType.LAND_USE_CERTIFICATE: "Land use right certificate",
    DocType.PROPERTY_PHOTOS: "Photos of the property",
    DocType.VEHICLE_REGISTRATION: "Vehicle registration certificate",
    DocType.VEHICLE_PHOTOS: "Photos of the car",
    DocType.VEHICLE_INSURANCE: "Vehicle physical damage insurance",
    DocType.SPOUSE_CONSENT: "Spouse's written consent to the pledge",
}
