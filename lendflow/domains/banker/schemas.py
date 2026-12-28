"""Banker-domain DTOs (mirroring ``apps/banker-web/src/api/types.ts``)."""

from __future__ import annotations

from typing import Any

from lendflow.core.schema import ApiModel


class Ocr(ApiModel):
    full_name: str
    id_number: str
    date_of_birth: str
    gender: str | None = None
    expiry_date: str
    address: str


class CustomerProfile(ApiModel):
    employment_type: str
    occupation: str | None = None
    employer_name: str | None = None
    monthly_income: int
    existing_monthly_debt: int
    current_address_same_as_id: bool = True
    current_address: str | None = None


class DocumentReview(ApiModel):
    verdict: str
    reason_code: str | None = None
    note: str | None = None
    decided_by: str | None = None
    decided_at: str | None = None


class DocumentView(ApiModel):
    id: str
    type: str
    file_name: str
    content_type: str | None
    size: int | None
    after_info_request: bool | None
    url: str | None
    scan_status: str
    uploaded_at: str | None
    review: DocumentReview | None


class KycDecision(ApiModel):
    decision: str
    reason_code: str | None = None
    requested_doc_types: list[str] | None = None
    note: str | None = None
    decided_by: str | None = None
    decided_at: str | None = None


class KycCaseSummary(ApiModel):
    id: str
    customer_id: str
    full_name: str | None
    phone: str | None
    priority: str
    status: str
    review_flags: list[str] | None
    aml_result: str | None
    face_score: int | None
    info_request_rounds: int
    submitted_at: str
    sla_breached: bool


class KycCaseDetail(ApiModel):
    summary: KycCaseSummary
    ocr: Ocr | None
    profile: CustomerProfile | None
    manual_data: bool
    ekyc_attempts: int
    documents: list[DocumentView]
    ekyc_image_urls: dict[str, str]
    decision: KycDecision | None
    kyc_level: str | None
    assignee: str | None
    persona: str | None


class ScoreFactor(ApiModel):
    factor: str
    points: int
    note: str | None = None


class Quote(ApiModel):
    rate: float
    emi: int
    total_interest: int
    total_payable: int
    fee: int
    net_amount: int
    indicative_grade: str | None


class LoanDecision(ApiModel):
    decision: str
    amount: int
    term_months: int
    annual_rate: float
    fee: int
    reason_code: str | None = None
    note: str | None = None
    decided_by: str | None = None
    authority_level: str | None = None
    decided_at: str | None = None


class Offer(ApiModel):
    amount: int
    term_months: int
    annual_rate: float
    emi: int
    expires_on: str


class ApplicationSummary(ApiModel):
    id: str
    customer_id: str
    full_name: str | None
    product: str
    amount: int
    term_months: int
    purpose: str | None
    status: str
    credit_score: int | None
    risk_grade: str | None
    dti: float | None
    auto_outcome: str | None
    reason_codes: list[str] | None
    annual_rate: float | None
    collateral_status: str | None
    created_at: str
    sla_breached: bool


class AppraisalView(ApiModel):
    id: str
    collateral_id: str
    type: str
    description: str | None
    declared_value: int
    manufacture_year: int | None
    ownership: str | None
    status: str
    appraiser: str | None
    value: int | None
    max_ltv: int
    max_amount: int | None
    valid_until: str | None
    note: str | None
    rejection_reason: str | None
    created_on: str
    due_on: str
    appraised_at: str | None
    documents: list[DocumentView]
    sla_breached: bool


class CreditProfileView(ApiModel):
    customer_id: str
    verified: bool
    kyc_decided_by: str | None
    outstanding_total: int
    monthly_commitment: int
    has_overdue: bool
    max_dpd: int
    settled_on_time: int
    active_contracts: int
    updated_at: str | None


class AuditView(ApiModel):
    at: str
    actor: str | None
    role: str | None
    action: str
    from_status: str | None
    to_status: str | None
    reason: str | None


class ApplicationDetail(ApiModel):
    summary: ApplicationSummary
    quote: Quote | None
    decision: LoanDecision | None
    offer: Offer | None
    collateral: dict[str, Any] | None
    appraisal: AppraisalView | None
    score_breakdown: list[ScoreFactor] | None
    customer_profile: CustomerProfile | None
    ocr: Ocr | None
    credit_profile: CreditProfileView | None
    audit_trail: list[AuditView]
    max_approvable_amount: int | None
    requires_escalation: bool


class Customer360(ApiModel):
    """The whole customer file a banker opens from any queue (design section 8.2)."""

    customer_id: str
    ocr: Ocr | None
    profile: CustomerProfile | None
    credit_profile: CreditProfileView | None
    kyc_cases: list[KycCaseSummary]
    applications: list[ApplicationSummary]
    appraisals: list[AppraisalView]
    audit_trail: list[AuditView]


class SuggestedValue(ApiModel):
    suggested_value: int | None = None


# ---------------- requests ----------------


class AppraisalResultRequest(ApiModel):
    outcome: str | None = None
    value: int | None = None
    note: str | None = None
    rejection_reason: str | None = None


class KycDecisionRequest(ApiModel):
    decision: str | None = None
    reason_code: str | None = None
    doc_types: list[str] | None = None
    note: str | None = None


class DocumentReviewRequest(ApiModel):
    verdict: str | None = None
    reason_code: str | None = None
    note: str | None = None


class LoanDecisionRequest(ApiModel):
    decision: str | None = None
    amount: int | None = None
    term_months: int | None = None
    reason_code: str | None = None
    note: str | None = None


class EscalateRequest(ApiModel):
    note: str | None = None
