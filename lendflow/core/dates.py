"""Date arithmetic for schedules and deadlines.

Ported from the Java `platform-common` `Dates` class. All of it runs on the business date, never
the machine clock, so schedule and overdue calculations are deterministic.
"""

from __future__ import annotations

import calendar
from datetime import date


def add_months(from_date: date, months: int, cap_day_of_month: int = 31) -> date:
    """Add months, never going past ``cap_day_of_month`` (repayment days stop at 28).

    Mirrors Java's ``Dates.addMonths``: the resulting day is the smallest of the source day, the
    cap, and the number of days in the shifted month.
    """
    total = from_date.month - 1 + months
    year = from_date.year + total // 12
    month = total % 12 + 1
    days_in_month = calendar.monthrange(year, month)[1]
    day = min(from_date.day, cap_day_of_month, days_in_month)
    return date(year, month, day)


def days_between(from_date: date, to_date: date) -> int:
    """Signed day count, matching ``ChronoUnit.DAYS.between``."""
    return (to_date - from_date).days


def age_on(date_of_birth: date, on_date: date) -> int:
    """Whole years between birth and ``on_date`` (``ChronoUnit.YEARS.between``)."""
    years = on_date.year - date_of_birth.year
    if (on_date.month, on_date.day) < (date_of_birth.month, date_of_birth.day):
        years -= 1
    return years
