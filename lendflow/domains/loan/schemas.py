"""Loan-domain request and response DTOs.

The customer-facing contract view (mirroring ``apps/customer-web``) and the operations view
(mirroring ``apps/loan-ops-web``) are both served from the one ``Contract`` row.
"""

from __future__ import annotations

from lendflow.core.schema import ApiModel
from lendflow.domains.customer.schemas import CollateralView as CustomerCollateralView
from lendflow.domains.loan.enums import PaymentType


class ScheduleRow(ApiModel):
    no: int
    due_date: str
    principal: int
    interest: int
    amount: int
    paid_amount: int
    status: str


class NextDue(ApiModel):
    due_date: str
    amount: int


class CustomerAllocation(ApiModel):
    penalty: int
    overdue_interest: int
    overdue_principal: int
    interest: int
    principal: int


class CustomerPaymentView(ApiModel):
    id: str
    type: str
    amount: int
    created_at: str
    status: str
    allocation: CustomerAllocation | None


class ContractView(ApiModel):
    contract_no: str
    application_id: str
    product: str
    principal: int
    rate: float
    term_months: int
    fee: int
    net_amount: int
    emi: int
    status: str
    created_at: str
    sign_deadline: str
    signed_at: str | None
    disbursed_at: str | None
    first_due_date: str | None
    outstanding_principal: int
    total_outstanding: int
    overdue_amount: int
    penalty_accrued: int
    dpd: int
    debt_group: int
    next_due: NextDue | None
    schedule: list[ScheduleRow]
    payments: list[CustomerPaymentView]
    collateral: CustomerCollateralView | None
    syncing: bool


class SettlementQuote(ApiModel):
    as_of: str
    outstanding_principal: int
    accrued_interest: int
    overdue_amount: int
    penalty: int
    fee_rate: int
    fee: int
    total: int


class SignRequest(ApiModel):
    challenge_id: str | None = None
    code: str | None = None
    agree: bool = False


class PaymentRequest(ApiModel):
    """Customer payment body (``POST /api/payments``)."""

    contract_no: str | None = None
    type: PaymentType = PaymentType.INSTALLMENT
    amount: int | None = None


# ---------------- operations (loan-ops-web) ----------------


class OpsAllocation(ApiModel):
    penalty: int | None
    overdue_interest: int | None
    overdue_principal: int | None
    interest: int | None
    principal: int | None
    fee: int | None


class OpsPaymentView(ApiModel):
    id: str
    type: str
    source: str
    amount: int
    value_date: str
    status: str
    allocation: OpsAllocation | None
    created_at: str
    recorded_by: str | None
    note: str | None


class OrderView(ApiModel):
    id: str
    contract_no: str
    maker: str | None
    checker: str | None
    status: str
    amount: int
    created_at: str
    decided_at: str | None
    reject_reason: str | None
    transaction_ref: str | None
    note: str | None


class CollateralView(ApiModel):
    """The security over a collateral, as operations see it."""

    collateral_id: str
    contract_no: str | None
    customer_id: str
    type: str
    status: str
    value: int | None
    max_ltv: int | None
    max_amount: int | None
    valid_until: str | None
    registration_no: str | None
    registered_on: str | None
    maker: str | None
    checker: str | None
    released_on: str | None
    release_due_on: str | None
    release_sla_breached: bool
    note: str | None = None


class ContractSummary(ApiModel):
    contract_no: str
    application_id: str
    customer_id: str
    borrower_name: str | None
    product: str
    principal: int
    rate: float
    term_months: int
    emi: int
    status: str
    disbursed_on: str | None
    first_due_date: str | None
    outstanding_principal: int
    total_outstanding: int
    overdue_amount: int
    penalty_accrued: int
    dpd: int
    debt_group: int
    next_due_date: str | None
    sign_deadline: str | None
    collateral_pending: bool
    collateral_status: str | None


class ContractDetail(ApiModel):
    summary: ContractSummary
    fee: int
    net_amount: int
    created_at: str
    signed_at: str | None
    last_due_date: str | None
    schedule: list[ScheduleRow]
    payments: list[OpsPaymentView]
    disbursements: list[OrderView]
    collateral: CollateralView | None


class EodRunView(ApiModel):
    business_date: str
    status: str
    contracts_processed: int
    status_changes: int
    started_at: str
    finished_at: str | None
    note: str | None


class OpsPaymentRequest(ApiModel):
    type: PaymentType = PaymentType.INSTALLMENT
    amount: int | None = None
    note: str | None = None


class DisbursementCreateRequest(ApiModel):
    note: str | None = None


class PledgeRequest(ApiModel):
    registration_no: str | None = None
    registered_on: str | None = None
    note: str | None = None


class RejectRequest(ApiModel):
    reason: str | None = None
