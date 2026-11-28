"""What a customer is told when a banker refuses one of their files.

The officer picks a code from a closed set, never a sentence: a note they typed is shown as well,
but the reason itself must read the same to every customer and be translatable. Ported from the
Java ``DocReasonText``.
"""

from __future__ import annotations

_TEXT: dict[str, str] = {
    "UNREADABLE": "This file was too blurred or too dark to read.",
    "WRONG_DOCUMENT": "This is not the document we asked for.",
    "EXPIRED": "This document is out of date.",
    "INCOMPLETE": "Part of this document is missing.",
    "NAME_MISMATCH": "The name on this document is not yours.",
    "ALTERED": "This document appears to have been changed.",
    "OTHER": "We cannot use this file.",
}


def text_for(reason_code: str | None) -> str:
    return _TEXT.get(reason_code or "", _TEXT["OTHER"])


def known(reason_code: str | None) -> bool:
    """True for a code this module has wording for, so a banker cannot invent one."""
    return reason_code in _TEXT
