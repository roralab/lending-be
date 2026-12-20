"""One-time codes for registration and for signing a contract (design section 6.1).

Six digits, valid 120 seconds, resend after 60 seconds, at most 3 resends per 15 minutes, locked
for 30 minutes after 5 wrong attempts. Ported from the Java ``OtpService``. OTP timing runs on the
wall clock (seconds matter), unlike the business-date clock used for schedules.

A local environment can make this easier with ``OTP_MODE``: ``random`` is the real thing,
``fixed`` always issues ``OTP_CODE``, and ``off`` asks for no code at all when registering.
"""

from __future__ import annotations

import logging
import secrets
from datetime import UTC, datetime, timedelta

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from lendflow.core import mailer
from lendflow.core.config import Settings, get_settings
from lendflow.core.dates import ensure_utc
from lendflow.core.errors import ApiException
from lendflow.core.faults import FaultKeys, faults
from lendflow.core.formatting import clock
from lendflow.core.ids import next_id
from lendflow.core.messages import msg
from lendflow.core.security import hash_password, verify_password
from lendflow.domains.customer import rules
from lendflow.domains.customer.enums import OtpPurpose
from lendflow.domains.customer.schemas import OtpChallengeView, OtpSettingsView
from lendflow.models.otp import OtpChallenge

log = logging.getLogger(__name__)

# The code the fixed-otp Lab switch has always used; kept so tests can rely on it.
_FAULT_CODE = "123456"


def _fixed_code(settings: Settings) -> str:
    code = settings.otp_code.strip()
    return code if rules.OTP_CODE.match(code) else _FAULT_CODE


def known_code(settings: Settings | None = None) -> str | None:
    """The code a local environment can be told, or ``None`` when codes are random and secret."""
    settings = settings or get_settings()
    if faults.enabled(FaultKeys.FIXED_OTP):
        return _FAULT_CODE
    return None if settings.otp_mode == "random" else _fixed_code(settings)


def settings_view(settings: Settings | None = None) -> OtpSettingsView:
    """What the customer app needs before it draws the registration screens."""
    settings = settings or get_settings()
    return OtpSettingsView(
        mode=settings.otp_mode, code=known_code(settings), auto_verify=settings.otp_mode == "off"
    )


def _new_code(settings: Settings) -> str:
    if faults.enabled(FaultKeys.FIXED_OTP):
        return _FAULT_CODE
    if settings.otp_mode != "random":
        return _fixed_code(settings)
    return str(100_000 + secrets.randbelow(900_000))


def _skipped(challenge: OtpChallenge, settings: Settings) -> bool:
    """True when this challenge is not checked at all: registration with ``OTP_MODE=off``."""
    return settings.otp_mode == "off" and challenge.purpose == OtpPurpose.REGISTER


def mask_phone(phone: str) -> str:
    return phone[:3] + "****" + phone[-3:]


def _recent_sends(challenge: OtpChallenge, now: datetime) -> list[int]:
    since = int((now - timedelta(minutes=15)).timestamp() * 1000)
    return sorted(t for t in challenge.send_times if t > since)


async def create(
    session: AsyncSession, purpose: OtpPurpose, subject: str, phone: str, email: str
) -> OtpChallenge:
    """Issue a fresh challenge, retiring any unused one for the same subject and purpose."""
    settings = get_settings()
    previous = (
        await session.exec(
            select(OtpChallenge)
            .where(OtpChallenge.subject == subject)
            .where(OtpChallenge.purpose == purpose)
            .where(col(OtpChallenge.used).is_(False))
        )
    ).all()
    for row in previous:
        await session.delete(row)

    code = _new_code(settings)
    now = datetime.now(UTC)
    challenge = OtpChallenge(
        id=await next_id(session, "OTP"),
        purpose=purpose,
        subject=subject,
        phone=phone,
        code_hash=hash_password(code),
        sent_at=now,
        expires_at=now + timedelta(seconds=rules.OTP_VALIDITY_SECONDS),
        send_times=[int(now.timestamp() * 1000)],
    )
    session.add(challenge)
    await _deliver(challenge, email, code)
    return challenge


async def open_challenge(
    session: AsyncSession, purpose: OtpPurpose, subject: str
) -> OtpChallenge | None:
    """The unused challenge for a subject, if there is one; ``create`` never leaves two."""
    return (
        await session.exec(
            select(OtpChallenge)
            .where(OtpChallenge.subject == subject)
            .where(OtpChallenge.purpose == purpose)
            .where(col(OtpChallenge.used).is_(False))
        )
    ).first()


def resend_wait_seconds(challenge: OtpChallenge) -> int:
    allowed_at = ensure_utc(challenge.sent_at) + timedelta(seconds=rules.OTP_RESEND_AFTER_SECONDS)
    return int((allowed_at - datetime.now(UTC)).total_seconds())


async def resend(session: AsyncSession, challenge: OtpChallenge, email: str) -> None:
    settings = get_settings()
    now = datetime.now(UTC)
    if challenge.locked_until is not None and ensure_utc(challenge.locked_until) > now:
        raise ApiException(
            423, "OTP_LOCKED", msg("OTP_LOCKED", until=clock(ensure_utc(challenge.locked_until)))
        )
    wait = resend_wait_seconds(challenge)
    if wait > 0:
        raise ApiException(
            429,
            "OTP_RESEND_TOO_SOON",
            msg("OTP_RESEND_TOO_SOON", seconds=wait),
            details={"retryAfterSeconds": wait},
        )
    recent = _recent_sends(challenge, now)
    if len(recent) >= rules.OTP_MAX_RESENDS_PER_15_MIN + 1:
        until = datetime.fromtimestamp(recent[0] / 1000, UTC) + timedelta(minutes=15)
        raise ApiException(429, "OTP_RESEND_LIMIT", msg("OTP_RESEND_LIMIT", until=clock(until)))

    code = _new_code(settings)
    challenge.code_hash = hash_password(code)
    challenge.sent_at = now
    challenge.expires_at = now + timedelta(seconds=rules.OTP_VALIDITY_SECONDS)
    challenge.send_times = [*challenge.send_times, int(now.timestamp() * 1000)]
    session.add(challenge)
    await _deliver(challenge, email, code)


async def verify(session: AsyncSession, challenge: OtpChallenge, code: str | None) -> None:
    """Check a code and mark the challenge used; each failure path has its own message.

    Wrong-attempt and lock state are committed before raising so they survive across requests.
    The successful ``used`` flag is left for the caller to commit alongside its own change.
    """
    settings = get_settings()
    now = datetime.now(UTC)

    if _skipped(challenge, settings):
        if challenge.used:
            raise ApiException.conflict("INVALID_TRANSITION")
        challenge.used = True
        session.add(challenge)
        log.warning(
            "TEST AFFORDANCE: registration code not checked (OTP_MODE=off) id=%s", challenge.id
        )
        return

    if code is None or not rules.OTP_CODE.match(code):
        raise ApiException(422, "OTP_FORMAT", msg("OTP_FORMAT"), fields={"code": msg("OTP_FORMAT")})
    if challenge.locked_until is not None and ensure_utc(challenge.locked_until) > now:
        raise ApiException(
            423, "OTP_LOCKED", msg("OTP_LOCKED", until=clock(ensure_utc(challenge.locked_until)))
        )
    if challenge.used:
        raise ApiException.conflict("INVALID_TRANSITION")
    if not faults.enabled(FaultKeys.OTP_EXPIRY_IGNORED) and now > ensure_utc(challenge.expires_at):
        raise ApiException.code_(422, "OTP_EXPIRED")

    if not verify_password(code, challenge.code_hash):
        challenge.wrong_attempts += 1
        if challenge.wrong_attempts >= rules.OTP_MAX_WRONG_ATTEMPTS:
            challenge.locked_until = now + timedelta(minutes=rules.OTP_LOCK_MINUTES)
            session.add(challenge)
            await session.commit()
            raise ApiException(
                423, "OTP_LOCKED", msg("OTP_LOCKED", until=clock(challenge.locked_until))
            )
        session.add(challenge)
        await session.commit()
        raise ApiException(
            422,
            "OTP_INVALID",
            msg("OTP_INVALID", left=rules.OTP_MAX_WRONG_ATTEMPTS - challenge.wrong_attempts),
        )

    challenge.used = True
    session.add(challenge)


def view(challenge: OtpChallenge, settings: Settings | None = None) -> OtpChallengeView:
    settings = settings or get_settings()
    now = datetime.now(UTC)
    recent = len(_recent_sends(challenge, now))
    expires_in = max(0, int((ensure_utc(challenge.expires_at) - now).total_seconds()))
    resend_in = max(0, resend_wait_seconds(challenge))
    return OtpChallengeView(
        challenge_id=challenge.id,
        masked_phone=mask_phone(challenge.phone),
        expires_in_seconds=expires_in,
        resend_available_in_seconds=resend_in,
        resends_left=max(0, rules.OTP_MAX_RESENDS_PER_15_MIN + 1 - recent),
        code=known_code(settings),
        auto_verify=_skipped(challenge, settings),
    )


async def _deliver(challenge: OtpChallenge, email: str, code: str) -> None:
    what = (
        "verify your mobile number"
        if challenge.purpose == OtpPurpose.REGISTER
        else f"sign contract {challenge.subject}"
    )
    await mailer.send(
        email,
        f"Your LendFlow code: {code}",
        f"Use {code} to {what}. The code expires in 2 minutes."
        f" SMS to {challenge.phone} (simulated).",
    )
