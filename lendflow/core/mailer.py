"""Outbound email.

The simulation sends OTP codes and onboarding notices by email. In development (and tests) the
message is logged rather than delivered, which is enough to read a code off the log; when an SMTP
host is reachable (Mailpit in the compose stack, or a real relay) it is sent there. Ported from the
Java ``Mailer``. Sending is best-effort and never blocks or fails the request that triggered it.
"""

from __future__ import annotations

import logging

from lendflow.core.config import get_settings

log = logging.getLogger(__name__)


async def send(to: str, subject: str, body: str) -> None:
    settings = get_settings()
    # Dev and tests: just log it. The OTP code is in the body, which is all a tester needs.
    if settings.is_prod is False and settings.mail_host in ("localhost", "127.0.0.1", ""):
        log.info("email (not sent) to=%s subject=%s\n%s", to, subject, body)
        return
    try:
        from email.message import EmailMessage

        import aiosmtplib

        message = EmailMessage()
        message["From"] = settings.mail_from
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        await aiosmtplib.send(
            message, hostname=settings.mail_host, port=settings.mail_port, timeout=5
        )
    except Exception as exc:  # delivery is best-effort; a dead relay must not fail registration
        log.warning("could not send email to %s: %s", to, exc)
