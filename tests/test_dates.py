"""Date arithmetic used by schedules and deadlines."""

from __future__ import annotations

from datetime import date

from lendflow.core import dates


def test_add_months_caps_day_of_month() -> None:
    # 31 Jan + 1 month, capped at 28, lands on 28 Feb.
    assert dates.add_months(date(2026, 1, 31), 1, 28) == date(2026, 2, 28)


def test_add_months_respects_short_months() -> None:
    # 31 Jan + 1 month with no cap still cannot be 31 Feb; clamps to the month length.
    assert dates.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)


def test_add_months_crosses_year() -> None:
    assert dates.add_months(date(2026, 11, 15), 3) == date(2027, 2, 15)


def test_days_between_is_signed() -> None:
    assert dates.days_between(date(2026, 11, 15), date(2026, 11, 25)) == 10
    assert dates.days_between(date(2026, 11, 25), date(2026, 11, 15)) == -10


def test_age_on_before_and_after_birthday() -> None:
    dob = date(2000, 11, 28)
    assert dates.age_on(dob, date(2026, 11, 27)) == 25
    assert dates.age_on(dob, date(2026, 11, 28)) == 26


def test_is_iso_date_accepts_only_days_that_exist() -> None:
    assert dates.is_iso_date("1992-02-29")
    for text in ("", "1990-02-30", "1990-13-01", "19900101", "1990-1-1", "1990-01-01\n"):
        assert not dates.is_iso_date(text), text
