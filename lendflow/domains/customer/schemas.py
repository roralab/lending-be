"""Customer-domain request and response DTOs.

camelCase on the wire (see ``ApiModel``), mirroring ``apps/customer-web/src/api/types.ts`` field
for field. Registration/OTP/sign-in and the ``/api/me`` view live here; later phases add the
onboarding, loan and contract views to this module.
"""

from __future__ import annotations

from lendflow.core.schema import ApiModel
from lendflow.domains.customer.enums import (
    CollateralType,
    EmploymentType,
    OnboardingStatus,
    Ownership,
    Product,
)


class RegisterRequest(ApiModel):
    # Left optional so the service can return the exact field-level messages the frontend expects,
    # rather than FastAPI's generic "field required".
    phone: str | None = None
    email: str | None = None
    password: str | None = None
    accept_terms: bool = False


class OtpChallengeView(ApiModel):
    challenge_id: str
    masked_phone: str
    expires_in_seconds: int
    resend_available_in_seconds: int
    resends_left: int
    # Filled only when this environment uses a known code (OTP_MODE=fixed/off, or fixed-otp fault).
    code: str | None = None
    # True when no code is asked for: the step verifies itself (OTP_MODE=off).
    auto_verify: bool = False


class OtpSettingsView(ApiModel):
    mode: str
    code: str | None = None
    auto_verify: bool = False


class VerifyOtpRequest(ApiModel):
    challenge_id: str
    code: str | None = None


class VerifyOtpResponse(ApiModel):
    customer_id: str
    onboarding_status: str


class ResendOtpRequest(ApiModel):
    challenge_id: str


class TokenRequest(ApiModel):
    phone: str | None = None
    password: str | None = None


class TokenResponse(ApiModel):
    access_token: str
    expires_in: int
    token_type: str = "Bearer"  # noqa: S105  (OAuth token-type label, not a secret)


class Me(ApiModel):
    customer_id: str
    phone: str
    email: str
    full_name: str | None
    onboarding_status: OnboardingStatus
    business_date: str
    unread_notifications: int


# ---------------- onboarding / eKYC / documents ----------------


class OcrData(ApiModel):
    full_name: str
    id_number: str
    date_of_birth: str
    gender: str
    expiry_date: str
    address: str


class IdCardView(ApiModel):
    ocr: OcrData
    manual_data: bool
    confirmed: bool
    front_file_name: str
    back_file_name: str


class SelfieView(ApiModel):
    face_score: int
    passed: bool


class EkycView(ApiModel):
    id_card: IdCardView | None
    selfie: SelfieView | None
    ocr_failures: int
    can_enter_manually: bool
    face_attempts_left_today: int
    locked_until: str | None
    review_flags: list[str]


class DocumentReview(ApiModel):
    verdict: str
    reason_code: str | None
    reason: str
    note: str | None
    reviewed_at: str | None


class DocumentItem(ApiModel):
    id: str
    type: str
    file_name: str
    size: int
    content_type: str
    uploaded_at: str
    after_info_request: bool
    scan_status: str
    review: DocumentReview | None


class Profile(ApiModel):
    employment_type: EmploymentType
    occupation: str
    employer_name: str
    monthly_income: int
    existing_monthly_debt: int
    current_address_same_as_id: bool
    current_address: str


class ProfileInput(ApiModel):
    # Lenient so the service can return the exact field-level messages the frontend expects.
    employment_type: str | None = None
    occupation: str | None = None
    employer_name: str | None = None
    monthly_income: int | None = None
    existing_monthly_debt: int | None = None
    current_address_same_as_id: bool = True
    current_address: str | None = None


class InfoRequestView(ApiModel):
    doc_types: list[str]
    note: str
    requested_at: str
    round: int


class RejectionView(ApiModel):
    reason_code: str
    message: str


class OnboardingView(ApiModel):
    status: OnboardingStatus
    ekyc: EkycView
    profile: Profile | None
    documents: list[DocumentItem]
    required_doc_types: list[str]
    info_request: InfoRequestView | None
    rejection: RejectionView | None
    submitted_at: str | None
    verified_at: str | None
    syncing: bool


class ManualIdRequest(ApiModel):
    full_name: str | None = None
    id_number: str | None = None
    date_of_birth: str | None = None
    gender: str | None = None
    expiry_date: str | None = None
    address: str | None = None


class ConfirmIdRequest(ApiModel):
    full_name: str | None = None
    date_of_birth: str | None = None


# ---------------- loans ----------------


class QuoteRequest(ApiModel):
    product: Product | None = None
    amount: int | None = None
    term_months: int | None = None
    collateral_type: CollateralType | None = None


class Quote(ApiModel):
    rate: float
    emi: int
    total_interest: int
    total_payable: int
    fee: int
    net_amount: int
    indicative_grade: str | None = None


class Assessment(ApiModel):
    score: int
    grade: str
    dti: float
    outcome: str
    reason_codes: list[str]


class Decision(ApiModel):
    amount: int
    term_months: int
    rate: float
    fee: int
    decided_at: str
    reason_code: str | None
    message: str | None


class Offer(ApiModel):
    amount: int
    term_months: int
    rate: float
    emi: int
    expires_on: str


class HistoryEntry(ApiModel):
    status: str
    at: str
    note: str | None = None


class AppraisalView(ApiModel):
    value: int
    max_ltv: int
    max_amount: int
    valid_until: str
    appraised_at: str
    note: str


class PledgeView(ApiModel):
    registration_no: str
    registered_at: str


class CollateralInput(ApiModel):
    type: CollateralType | None = None
    description: str | None = None
    estimated_value: int | None = None
    ownership: Ownership | None = None
    manufacture_year: int | None = None
    document_ids: list[str] | None = None


class CollateralView(ApiModel):
    id: str
    type: CollateralType
    description: str
    estimated_value: int
    ownership: Ownership
    manufacture_year: int | None = None
    status: str
    documents: list[DocumentItem]
    appraisal: AppraisalView | None
    rejection_reason: str | None
    pledge: PledgeView | None
    released_at: str | None


class LoanRequestInput(ApiModel):
    product: Product | None = None
    amount: int | None = None
    term_months: int | None = None
    purpose: str | None = None
    collateral: CollateralInput | None = None


class LoanApplicationView(ApiModel):
    id: str
    product: Product
    amount: int
    term_months: int
    purpose: str
    status: str
    created_at: str
    updated_at: str
    quote: Quote
    assessment: Assessment | None
    decision: Decision | None
    offer: Offer | None
    collateral: CollateralView | None
    contract_no: str | None
    history: list[HistoryEntry]
    syncing: bool


class OfferResponseRequest(ApiModel):
    accept: bool = False


# ---------------- loan drafts ----------------


class CollateralDraftInput(ApiModel):
    type: str | None = None
    description: str | None = None
    estimated_value: int | None = None
    manufacture_year: int | None = None
    ownership: str | None = None
    document_ids: list[str] | None = None


class CollateralDraftView(CollateralDraftInput):
    # The files themselves, not only their ids: the form shows them again when it comes back.
    documents: list[DocumentItem]


class LoanDraftInput(ApiModel):
    amount: int | None = None
    term_months: int | None = None
    purpose: str | None = None
    step: str | None = None
    collateral: CollateralDraftInput | None = None


class LoanDraftView(ApiModel):
    product: Product
    amount: int | None
    term_months: int | None
    purpose: str | None
    step: str | None
    collateral: CollateralDraftView | None
    started_at: str
    updated_at: str
    kept_until: str


# ---------------- notifications ----------------


class NotificationItem(ApiModel):
    id: str
    at: str
    title: str
    body: str
    read: bool
    link: str | None
