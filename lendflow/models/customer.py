"""The customer record (design section 8.1).

One row per registered customer, carrying the whole onboarding state: identity verification
(eKYC), the personal-details profile, any information request or rejection from the bank, and the
timestamps that drive the state machine of design section 7.1. Ported from the Java ``Customer``
entity; the JSON blobs mirror its ``Json.*`` records and stay loosely typed here, with their shape
owned by the service layer.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import Column
from sqlmodel import Field, SQLModel

from lendflow.models._types import JSONColumn, TimestampColumn


class Customer(SQLModel, table=True):
    __tablename__ = "customers"

    id: str = Field(primary_key=True, max_length=16)
    phone: str = Field(max_length=10, unique=True, index=True)
    email: str = Field(max_length=255)
    password_hash: str | None = Field(default=None, max_length=255)

    status: str = Field(default="REGISTERED", max_length=24)
    created_at: datetime = Field(sa_column=Column(TimestampColumn, nullable=False))

    # eKYC / identity
    persona: str | None = Field(default=None, max_length=32)
    aml_result: str = Field(default="CLEAR", max_length=16)
    kyc_level: str | None = Field(default=None, max_length=16)
    ocr_failures: int = Field(default=0)
    id_card: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONColumn, nullable=True)
    )
    selfie: dict[str, Any] | None = Field(default=None, sa_column=Column(JSONColumn, nullable=True))
    face_failure_date: date | None = Field(default=None)
    face_failure_count: int = Field(default=0)
    # Business date on which the 24-hour eKYC lock ends.
    locked_until: date | None = Field(default=None)
    review_flags: list[str] = Field(
        default_factory=list, sa_column=Column(JSONColumn, nullable=False)
    )

    # Personal details and onboarding review
    profile: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONColumn, nullable=True)
    )
    info_request: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONColumn, nullable=True)
    )
    info_request_rounds: int = Field(default=0)
    rejection: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSONColumn, nullable=True)
    )
    submitted_at: datetime | None = Field(
        default=None, sa_column=Column(TimestampColumn, nullable=True)
    )
    verified_at: datetime | None = Field(
        default=None, sa_column=Column(TimestampColumn, nullable=True)
    )

    # True while app A is waiting for an event from app B about this customer.
    syncing: bool = Field(default=False)

    def face_failures_on(self, business_date: date) -> int:
        """Face-match failures recorded today; the daily counter resets with the business date."""
        return self.face_failure_count if self.face_failure_date == business_date else 0

    def add_flag(self, flag: str) -> None:
        if flag not in self.review_flags:
            self.review_flags = [*self.review_flags, flag]

    def remove_flag(self, flag: str) -> None:
        if flag in self.review_flags:
            self.review_flags = [f for f in self.review_flags if f != flag]
