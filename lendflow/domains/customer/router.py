"""HTTP routes of the customer domain.

Open auth endpoints under ``/api/auth`` (the customer has no token yet) and the authenticated
``/api/me``. Later phases add onboarding, loans, contracts and payments to this router. Paths and
shapes match ``apps/customer-web/src/api`` exactly.
"""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile, status
from fastapi.responses import Response

from lendflow.core import businessdate
from lendflow.core.db import SessionDep
from lendflow.core.errors import ApiException
from lendflow.core.storage import get_object_store, verify_signature
from lendflow.domains.customer import documents, ekyc, onboarding, registration, views
from lendflow.domains.customer.deps import CurrentCustomer
from lendflow.domains.customer.enums import DocType
from lendflow.domains.customer.schemas import (
    ConfirmIdRequest,
    DocumentItem,
    EkycView,
    ManualIdRequest,
    Me,
    OnboardingView,
    OtpChallengeView,
    OtpSettingsView,
    ProfileInput,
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


# ---------------- onboarding, eKYC, documents ----------------


@router.get("/api/onboarding")
async def get_onboarding(session: SessionDep, customer: CurrentCustomer) -> OnboardingView:
    await ekyc.unlock_if_due(session, customer)
    return await views.onboarding_view(session, customer)


@router.post("/api/ekyc/id-card")
async def upload_id_card(
    session: SessionDep,
    customer: CurrentCustomer,
    front: Annotated[UploadFile, File()],
    back: Annotated[UploadFile, File()],
) -> EkycView:
    return views.ekyc_view(await ekyc.upload_id_card(session, customer, front, back))


@router.post("/api/ekyc/id-card/manual")
async def manual_id_card(
    body: ManualIdRequest, session: SessionDep, customer: CurrentCustomer
) -> EkycView:
    return views.ekyc_view(await ekyc.enter_manually(session, customer, body))


@router.post("/api/ekyc/id-card/confirm")
async def confirm_id_card(
    body: ConfirmIdRequest, session: SessionDep, customer: CurrentCustomer
) -> EkycView:
    return views.ekyc_view(await ekyc.confirm(session, customer, body))


@router.post("/api/ekyc/selfie")
async def upload_selfie(
    session: SessionDep, customer: CurrentCustomer, selfie: Annotated[UploadFile, File()]
) -> EkycView:
    return views.ekyc_view(await ekyc.upload_selfie(session, customer, selfie))


@router.put("/api/profile")
async def save_profile(
    body: ProfileInput, session: SessionDep, customer: CurrentCustomer
) -> OnboardingView:
    return await onboarding.save_profile(session, customer, body)


@router.post("/api/documents", status_code=status.HTTP_201_CREATED)
async def upload_document(
    session: SessionDep,
    customer: CurrentCustomer,
    type: Annotated[DocType, Form()],
    file: Annotated[UploadFile, File()],
) -> DocumentItem:
    return await documents.upload(session, customer, type, file)


@router.delete("/api/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: str, session: SessionDep, customer: CurrentCustomer) -> None:
    await documents.delete(session, customer, document_id)


@router.post("/api/onboarding/submit")
async def submit_onboarding(session: SessionDep, customer: CurrentCustomer) -> OnboardingView:
    return await onboarding.submit(session, customer)


@router.post("/api/onboarding/resubmit")
async def resubmit_onboarding(session: SessionDep, customer: CurrentCustomer) -> OnboardingView:
    return await onboarding.resubmit(session, customer)


@router.get("/api/files/{object_path:path}")
async def serve_file(object_path: str, exp: str | None = None, sig: str | None = None) -> Response:
    """Serve an uploaded file for a signed, time-boxed link (no bearer token; ``<img src>``).

    The link carries its own authority the way a presigned URL does; an unsigned or expired one is
    refused, since a path on its own is somebody's payslip, not a secret.
    """
    try:
        valid = (
            exp is not None
            and sig is not None
            and verify_signature(object_path, int(exp), sig, int(time.time()))
        )
    except ValueError:
        valid = False
    if not valid:
        raise ApiException.code_(403, "FILE_LINK_INVALID")
    content = await get_object_store().get(object_path)
    media = (
        "application/pdf"
        if object_path.endswith(".pdf")
        else "image/png"
        if object_path.endswith(".png")
        else "image/jpeg"
    )
    return Response(
        content=content,
        media_type=media,
        headers={
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "X-Content-Type-Options": "nosniff",
        },
    )
