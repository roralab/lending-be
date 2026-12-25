"""Registration, mobile-number verification and sign-in (design sections 6.1 and 7.1).

The monolith signs its own JWT access tokens natively (see ``core.security``). A customer
registers with a phone and password and can immediately exchange them for a token. Verifying the
mobile number by OTP advances onboarding but is not required to sign in.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core.config import get_settings
from lendflow.core.errors import ApiException
from lendflow.core.ids import next_id
from lendflow.core.messages import msg
from lendflow.core.ratelimit import record_failed_sign_in, require_sign_in_budget
from lendflow.core.security import Roles, create_access_token, hash_password, verify_password
from lendflow.domains.customer import otp, rules
from lendflow.domains.customer.enums import OnboardingStatus, OtpPurpose
from lendflow.domains.customer.schemas import (
    OtpChallengeView,
    OtpSettingsView,
    RegisterRequest,
    TokenRequest,
    TokenResponse,
    VerifyOtpRequest,
    VerifyOtpResponse,
)
from lendflow.models.customer import Customer
from lendflow.models.ekyc_attempt import EkycAttempt
from lendflow.models.loan_draft import LoanDraft
from lendflow.models.notification import Notification
from lendflow.models.otp import OtpChallenge

log = logging.getLogger(__name__)


async def _by_phone(session: AsyncSession, phone: str) -> Customer | None:
    return (await session.exec(select(Customer).where(Customer.phone == phone))).first()


async def register(session: AsyncSession, request: RegisterRequest) -> OtpChallengeView:
    phone = (request.phone or "").strip()
    email = (request.email or "").strip().lower()

    fields: dict[str, str] = {}
    if (error := rules.validate_phone(phone)) is not None:
        fields["phone"] = error
    if (error := rules.validate_email(email)) is not None:
        fields["email"] = error
    if (error := rules.validate_password(request.password)) is not None:
        fields["password"] = error
    if not request.accept_terms:
        fields["acceptTerms"] = msg("TERMS_REQUIRED")
    if fields:
        raise ApiException.validation(fields)

    existing = await _by_phone(session, phone)
    if existing is not None and existing.status != OnboardingStatus.REGISTERED:
        raise ApiException(
            409, "PHONE_TAKEN", msg("PHONE_TAKEN"), fields={"phone": msg("PHONE_TAKEN")}
        )

    # Hashing is slow on purpose, so it comes before next_id: the id counter stays locked from there
    # until the commit, and every other registration waits for it.
    password_hash = hash_password(request.password or "")
    customer = existing or Customer(
        id=await next_id(session, "CUS"), phone=phone, email=email, created_at=datetime.now(UTC)
    )
    customer.phone = phone
    customer.email = email
    customer.password_hash = password_hash
    customer.status = OnboardingStatus.REGISTERED
    session.add(customer)

    challenge = await otp.create(session, OtpPurpose.REGISTER, customer.id, phone, email)
    await session.commit()
    log.info("customer registered id=%s phone=%s", customer.id, otp.mask_phone(phone))
    return otp.view(challenge)


async def verify(session: AsyncSession, request: VerifyOtpRequest) -> VerifyOtpResponse:
    challenge = await session.get(OtpChallenge, request.challenge_id)
    if challenge is None or challenge.purpose != OtpPurpose.REGISTER:
        raise ApiException.not_found("Code request")

    await otp.verify(session, challenge, request.code)

    customer = await session.get(Customer, challenge.subject)
    if customer is None:
        raise ApiException.not_found("Customer")
    if customer.status == OnboardingStatus.REGISTERED:
        customer.status = OnboardingStatus.PHONE_VERIFIED
        session.add(customer)
    await session.commit()
    return VerifyOtpResponse(customer_id=customer.id, onboarding_status=customer.status)


async def resend(session: AsyncSession, challenge_id: str) -> OtpChallengeView:
    challenge = await session.get(OtpChallenge, challenge_id)
    if challenge is None:
        raise ApiException.not_found("Code request")
    customer = await session.get(Customer, challenge.subject)
    email = customer.email if customer is not None else ""
    await otp.resend(session, challenge, email)
    await session.commit()
    return otp.view(challenge)


async def request_phone_code(session: AsyncSession, customer: Customer) -> OtpChallengeView:
    """A code for a signed-in customer who left registration before verifying their number.

    Carries on with the challenge they already have, so asking here does not get around the limits
    on how often a code is sent or guessed.
    """
    if customer.status != OnboardingStatus.REGISTERED:
        raise ApiException.conflict("INVALID_TRANSITION")
    challenge = await otp.open_challenge(session, OtpPurpose.REGISTER, customer.id)
    if challenge is None:
        challenge = await otp.create(
            session, OtpPurpose.REGISTER, customer.id, customer.phone, customer.email
        )
    elif otp.resend_wait_seconds(challenge) <= 0:
        await otp.resend(session, challenge, customer.email)
    # Otherwise a code went out moments ago and still works: show them where to enter it.
    await session.commit()
    return otp.view(challenge)


async def challenge_state(session: AsyncSession, challenge_id: str) -> OtpChallengeView:
    challenge = await session.get(OtpChallenge, challenge_id)
    if challenge is None:
        raise ApiException.not_found("Code request")
    return otp.view(challenge)


def otp_settings() -> OtpSettingsView:
    return otp.settings_view()


async def token(session: AsyncSession, request: TokenRequest) -> TokenResponse:
    settings = get_settings()
    phone = (request.phone or "").strip()
    require_sign_in_budget(phone)
    customer = await _by_phone(session, phone)
    if (
        customer is None
        or customer.password_hash is None
        or not verify_password(request.password or "", customer.password_hash)
    ):
        record_failed_sign_in(phone)
        raise ApiException.code_(401, "INVALID_CREDENTIALS")

    access = create_access_token(
        customer.id,
        [Roles.CUSTOMER],
        extra={"customerId": customer.id, "preferred_username": customer.phone},
        settings=settings,
    )
    return TokenResponse(access_token=access, expires_in=settings.access_token_ttl_minutes * 60)


async def delete_account(session: AsyncSession, customer: Customer) -> None:
    """Remove a customer who has not started the identity check, and everything kept about them.

    From the first eKYC attempt on, the account stays: its attempts count towards a daily limit
    that registering again must not reset, and the bank may already be reviewing it.
    """
    attempted = (
        await session.exec(select(EkycAttempt.id).where(EkycAttempt.customer_id == customer.id))
    ).first()
    before_ekyc = customer.status in (OnboardingStatus.REGISTERED, OnboardingStatus.PHONE_VERIFIED)
    if attempted is not None or not before_ekyc:
        raise ApiException.invalid_transition(customer.status)

    await session.exec(delete(OtpChallenge).where(col(OtpChallenge.subject) == customer.id))
    await session.exec(delete(LoanDraft).where(col(LoanDraft.customer_id) == customer.id))
    await session.exec(delete(Notification).where(col(Notification.customer_id) == customer.id))
    await session.delete(customer)
    await session.commit()
    log.info("customer account deleted id=%s", customer.id)
