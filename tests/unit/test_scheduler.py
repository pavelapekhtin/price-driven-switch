"""Cheapest-hours scheduler (PDS-070): pure function over one day's prices."""

import itertools

import pytest

from price_driven_switch.backend.scheduler import (
    cheapest_hours,
    longest_break,
    max_gap,
    schedule_summary,
)

pytestmark = pytest.mark.unit

RISING = [0.5 + h / 100 for h in range(24)]
FLAT = [1.0] * 24


def on_hours(states: list[bool]) -> list[int]:
    return [hour for hour, on in enumerate(states) if on]


# Max gap L --------------------------------------------------------------------


@pytest.mark.parametrize("n", range(1, 24))
def test_spread_zero_is_no_limit(n: int) -> None:
    # 24 - N off-hours in total: the largest break any layout can have.
    assert max_gap(n, 0.0) == 24 - n


@pytest.mark.parametrize(
    ("n", "expected"), [(1, 23), (2, 11), (5, 4), (6, 3), (8, 2), (12, 1), (23, 1)]
)
def test_spread_one_is_the_even_layout(n: int, expected: int) -> None:
    # ceil((24 - N) / N)
    assert max_gap(n, 1.0) == expected


@pytest.mark.parametrize(
    ("n", "spread", "expected"),
    [
        # L = floor(L0 - s * (L0 - L1) + 0.5), L0 = 24 - N, L1 = ceil((24 - N) / N)
        (6, 0.5, 11),  # 18 - 0.5 * 15 = 10.5 -> 11 (half rounds up)
        (6, 0.25, 14),  # 18 - 3.75 = 14.25
        (4, 0.5, 13),  # 20 - 0.5 * 15 = 12.5 -> 13
        (12, 0.5, 7),  # 12 - 0.5 * 11 = 6.5 -> 7
    ],
)
def test_spread_interpolates_rounded(n: int, spread: float, expected: int) -> None:
    assert max_gap(n, spread) == expected


@pytest.mark.parametrize("n", range(1, 25))
def test_max_gap_never_grows_with_spread(n: int) -> None:
    spreads = [i / 100 for i in range(101)]
    gaps = [max_gap(n, s) for s in spreads]
    assert all(a >= b for a, b in itertools.pairwise(gaps))


def test_max_gap_for_short_and_long_days() -> None:
    # DST days have 23 or 25 hours; the formula uses the day's length.
    assert max_gap(5, 1.0, hours=23) == 4
    assert max_gap(5, 0.0, hours=25) == 20


# Schedule -----------------------------------------------------------------------


@pytest.mark.parametrize("n", [1, 3, 7, 12, 23])
def test_spread_zero_gives_the_n_cheapest(n: int) -> None:
    prices = [((h * 7) % 24) / 10 for h in range(24)]  # all distinct
    expected = sorted(range(24), key=lambda h: prices[h])[:n]
    assert on_hours(cheapest_hours(prices, n, 0.0)) == sorted(expected)


def test_spread_one_on_a_flat_day_is_evenly_spaced() -> None:
    assert on_hours(cheapest_hours(FLAT, 6, 1.0)) == [0, 4, 8, 12, 16, 20]


def test_spread_one_respects_the_limit_including_overnight() -> None:
    # Prices rise all day: unlimited, the 6 cheapest are 0-5.
    assert on_hours(cheapest_hours(RISING, 6, 0.0)) == [0, 1, 2, 3, 4, 5]
    states = cheapest_hours(RISING, 6, 1.0)
    assert sum(states) == 6
    assert longest_break(states) <= 3
    assert on_hours(states) == [0, 4, 8, 12, 16, 20]


def test_spread_trades_price_for_spacing_exactly() -> None:
    # Two cheap clusters; L = 11 for N = 2 at s = 1 forbids picking both in one.
    prices = [0.1, 0.1] + [1.0] * 10 + [0.5] + [1.0] * 11
    assert on_hours(cheapest_hours(prices, 2, 0.0)) == [0, 1]
    assert on_hours(cheapest_hours(prices, 2, 1.0)) == [0, 12]


def test_result_is_optimal_against_brute_force() -> None:
    prices = [((h * 5 + 3) % 11) / 10 + h / 1000 for h in range(24)]
    n = 4
    for spread in (0.0, 0.3, 0.6, 1.0):
        limit = max_gap(n, spread)
        best = min(
            sum(prices[h] for h in combo)
            for combo in itertools.combinations(range(24), n)
            if longest_break([h in combo for h in range(24)]) <= limit
        )
        states = cheapest_hours(prices, n, spread)
        assert longest_break(states) <= limit
        assert sum(p for p, on in zip(prices, states, strict=True) if on) == (
            pytest.approx(best)
        )


def test_ties_go_to_the_earlier_hour() -> None:
    # Norgespris: energy flat; only the grid-rent step differs.
    prices = [0.8] * 6 + [1.1] * 16 + [0.8] * 2
    assert on_hours(cheapest_hours(prices, 4, 0.0)) == [0, 1, 2, 3]
    assert on_hours(cheapest_hours(FLAT, 3, 0.0)) == [0, 1, 2]


def test_float_noise_does_not_break_ties() -> None:
    prices = [0.1 + 0.2] * 12 + [0.3] * 12
    assert on_hours(cheapest_hours(prices, 2, 0.0)) == [0, 1]


def test_n_one_and_n_twenty_four() -> None:
    assert on_hours(cheapest_hours(RISING, 1, 1.0)) == [0]
    assert cheapest_hours(RISING, 24, 0.5) == [True] * 24


def test_n_zero_is_rejected() -> None:
    with pytest.raises(ValueError, match="hours_per_day"):
        cheapest_hours(RISING, 0, 0.5)


def test_spread_out_of_range_is_rejected() -> None:
    with pytest.raises(ValueError, match="spread"):
        cheapest_hours(RISING, 3, 1.5)


def test_unpublished_day_has_no_schedule() -> None:
    # Only today's prices exist: tomorrow's list is empty and so is its plan.
    assert cheapest_hours([], 6, 0.5) == []


def test_same_prices_give_the_same_answer() -> None:
    assert cheapest_hours(RISING, 5, 0.4) == cheapest_hours(list(RISING), 5, 0.4)


# Summary --------------------------------------------------------------------------


def test_longest_break_wraps_over_midnight() -> None:
    states = [h in (3, 20) for h in range(24)]
    # 4-19 is 16 h; 21-02 across midnight is 6 h.
    assert longest_break(states) == 16
    assert longest_break([h in (6, 10) for h in range(24)]) == 19
    assert longest_break([True] * 24) == 0
    assert longest_break([False] * 24) == 24


def test_schedule_summary() -> None:
    prices = [1.0] * 12 + [2.0] * 12
    states = [h < 6 for h in range(24)]
    summary = schedule_summary(prices, states)
    assert summary.hours_on == 6
    assert summary.average_on_price == pytest.approx(1.0)
    assert summary.day_average_price == pytest.approx(1.5)
    assert summary.longest_break == 18


def test_schedule_summary_with_nothing_on() -> None:
    summary = schedule_summary([1.0] * 24, [False] * 24)
    assert summary.hours_on == 0
    assert summary.average_on_price is None
    assert summary.longest_break == 24
