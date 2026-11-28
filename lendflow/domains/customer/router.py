"""HTTP routes of the customer domain.

Open auth endpoints under ``/api/auth`` (the customer has no token yet) and the authenticated
``/api/me``. Later phases add onboarding, loans, contracts and payments to this router. Paths and
shapes match ``apps/customer-web/src/api`` exactly.
"""

from __future__ import annotations

from fastapi import APIRouter, status

from lendflow.core import businessdate
from lendflow.core.db import SessionDep
from lendflow.domains.customer import registration
from lendflow.domains.customer.deps import CurrentCustomer
from lendflow.domains.customer.schemas import (
    Me,
    OtpChallengeView,
    OtpSettingsView,
    RegisterRequest,
    ResendOtpRequest,
    TokenRequest,
    TokenResponse,
    VerifyOtpRequest,
    VerifyOtpResponse,
)

router = APIRouter(tags=["customer"])


@router.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, session: SessionDep) -> OtpChallengeView:
    return await registration.register(session, body)


@router.get("/api/auth/otp-settings")
async def otp_settings() -> OtpSettingsView:
    return registration.otp_settings()


@router.get("/api/auth/otp/{challenge_id}")
async def otp_state(challenge_id: str, session: SessionDep) -> OtpChallengeView:
    return await registration.challenge_state(session, challenge_id)


@router.post("/api/auth/otp/verify")
async def verify_otp(body: VerifyOtpRequest, session: SessionDep) -> VerifyOtpResponse:
    return await registration.verify(session, body)


@router.post("/api/auth/otp/resend")
async def resend_otp(body: ResendOtpRequest, session: SessionDep) -> OtpChallengeView:
    return await registration.resend(session, body.challenge_id)


@router.post("/api/auth/token")
async def token(body: TokenRequest, session: SessionDep) -> TokenResponse:
    return await registration.token(session, body)


@router.get("/api/me")
async def me(customer: CurrentCustomer) -> Me:
    full_name = None
    if customer.id_card:
        ocr = customer.id_card.get("ocr") or {}
        full_name = ocr.get("fullName")
    return Me(
        customer_id=customer.id,
        phone=customer.phone,
        email=customer.email,
        full_name=full_name,
        onboarding_status=customer.status,
        business_date=businessdate.today().isoformat(),
        unread_notifications=0,
    )
