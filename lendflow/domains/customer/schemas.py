"""Customer-domain request and response DTOs.

camelCase on the wire (see ``ApiModel``), mirroring ``apps/customer-web/src/api/types.ts`` field
for field. Registration/OTP/sign-in and the ``/api/me`` view live here; later phases add the
onboarding, loan and contract views to this module.
"""

from __future__ import annotations

from lendflow.core.schema import ApiModel
from lendflow.domains.customer.enums import OnboardingStatus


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
