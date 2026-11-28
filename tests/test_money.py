"""Finance maths, checked against the worked examples in docs/requirements.md."""

from __future__ import annotations

from lendflow.core import money


def test_instalment_rounds_up_to_next_thousand() -> None:
    # 100,000,000 VND over 12 months at 16% p.a. (reducing balance), rounded up to 1,000 VND.
    result = money.instalment(100_000_000, 16.0, 12)
    assert result % 1_000 == 0
    assert 9_000_000 <= result <= 9_100_000


def test_instalment_zero_rate_is_straight_line() -> None:
    assert money.instalment(12_000_000, 0.0, 12) == 1_000_000


def test_instalment_rounded_down_is_at_most_rounded_up() -> None:
    down = money.instalment_rounded_down(100_000_000, 16.0, 12)
    up = money.instalment(100_000_000, 16.0, 12)
    assert down <= up
    assert down % 1_000 == 0


def test_disbursement_fee_one_percent_with_floor() -> None:
    assert money.disbursement_fee(100_000_000) == 1_000_000
    # 1% of 10,000,000 is 100,000, below the 200,000 floor.
    assert money.disbursement_fee(10_000_000) == 200_000


def test_disbursement_fee_half_up_rounding() -> None:
    # 1% of 150 is 1.5 -> rounds half UP to 2 (Java Math.round), not banker's 2.
    assert money.disbursement_fee(150) == 200_000  # floor still applies
    # Isolate the rounding: pick an amount where 1% is x.5 and above the floor.
    assert money.disbursement_fee(40_000_050) == 400_001  # 1% = 400000.5 -> 400001


def test_debt_group_boundaries() -> None:
    assert money.debt_group(0) == 1
    assert money.debt_group(9) == 1
    assert money.debt_group(10) == 2
    assert money.debt_group(90) == 2
    assert money.debt_group(91) == 3
    assert money.debt_group(180) == 3
    assert money.debt_group(181) == 4
    assert money.debt_group(360) == 4
    assert money.debt_group(361) == 5


def test_round_helpers() -> None:
    assert money.round_up_to(1_001, 1_000) == 2_000
    assert money.round_down_to(1_999, 1_000) == 1_000
