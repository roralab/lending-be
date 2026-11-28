"""Message catalog: substitution, a few exact strings, and key parity with the frontend."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from lendflow.core.messages import MSG, msg

# The frontend copy that must stay in lockstep (lendflow-web repo, customer app).
_FRONTEND_MESSAGES = (
    Path(__file__).resolve().parents[2]
    / "lendflow-web"
    / "apps"
    / "customer-web"
    / "src"
    / "shared"
    / "messages.ts"
)


def test_substitution_fills_placeholders() -> None:
    assert msg("OTP_INVALID", left=3) == "The code is incorrect. You have 3 attempts left."


def test_unknown_key_raises() -> None:
    with pytest.raises(KeyError):
        msg("NOPE")


def test_known_exact_strings() -> None:
    assert MSG["UNAUTHORIZED"] == "Your session has expired. Sign in again."
    assert MSG["NOT_FOUND"] == "We could not find what you asked for."


def test_no_message_is_empty() -> None:
    assert all(value for value in MSG.values())


def test_key_parity_with_frontend() -> None:
    if not _FRONTEND_MESSAGES.is_file():
        pytest.skip("frontend messages.ts not found next to this repo")
    text = _FRONTEND_MESSAGES.read_text(encoding="utf-8")
    # Keys are simple identifiers at the start of a line inside the MSG object.
    frontend_keys = set(re.findall(r"^\s{2}([A-Z][A-Z0-9_]+):\s", text, flags=re.MULTILINE))
    assert frontend_keys, "could not parse any keys from messages.ts"
    assert frontend_keys == set(MSG), (
        f"missing in backend: {frontend_keys - set(MSG)}; "
        f"extra in backend: {set(MSG) - frontend_keys}"
    )
