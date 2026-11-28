"""Formatting that appears inside fixed user-facing messages.

Ported from the Java ``platform-common`` ``Format`` class, which itself mirrors
``packages/ui/src/format.ts``. These produce the exact text the message catalog interpolates, so a
message like ``OTP_LOCKED`` reads identically to the original service.
"""

from __future__ import annotations

from datetime import date, datetime

from lendflow.core.businessdate import ZONE

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def vnd(amount: int) -> str:
    """``120000000`` -> ``"120,000,000 VND"``."""
    return f"{amount:,} VND"


def date_text(value: date | None) -> str:
    """``2026-11-15`` -> ``"15 Nov 2026"`` (an em dash when absent)."""
    if value is None:
        return "—"
    return f"{value.day} {_MONTHS[value.month - 1]} {value.year}"


def clock(moment: datetime) -> str:
    """Clock time in Asia/Ho_Chi_Minh (``HH:MM``), as the OTP lock messages use."""
    return moment.astimezone(ZONE).strftime("%H:%M")
