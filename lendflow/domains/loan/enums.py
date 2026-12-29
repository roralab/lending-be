"""Loan-domain enumerations (design sections 7.3 and 7.4)."""

from __future__ import annotations

from enum import StrEnum


class ContractStatus(StrEnum):
    PENDING_SIGNATURE = "PENDING_SIGNATURE"
    SIGNED = "SIGNED"
    PENDING_DISBURSEMENT = "PENDING_DISBURSEMENT"
    ACTIVE = "ACTIVE"
    OVERDUE = "OVERDUE"
    SETTLED = "SETTLED"
    CLOSED = "CLOSED"
    EXPIRED = "EXPIRED"


class PledgeStatus(StrEnum):
    """Where the security over a collateral stands (design section 7.4)."""

    APPRAISED = "APPRAISED"
    PENDING_PLEDGE = "PENDING_PLEDGE"
    PLEDGED = "PLEDGED"
    RELEASED = "RELEASED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class OrderStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class PaymentType(StrEnum):
    INSTALLMENT = "INSTALLMENT"
    SETTLEMENT = "SETTLEMENT"


class PaymentStatus(StrEnum):
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    REJECTED = "REJECTED"


class PaymentSource(StrEnum):
    CUSTOMER = "CUSTOMER"
    OPS = "OPS"


class ItemStatus(StrEnum):
    UPCOMING = "UPCOMING"
    DUE = "DUE"
    PARTIAL = "PARTIAL"
    PAID = "PAID"
    OVERDUE = "OVERDUE"
