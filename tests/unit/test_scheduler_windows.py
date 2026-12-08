"""Day/night window limits in the scheduler (PDS-051): pure functions."""

import itertools

import pytest

from price_driven_switch.backend.scheduler import (
    WindowLimits,
    cheapest_hours,
    cheapest_hours_in_windows,
    enforce_window_limits,
    longest_break,
)

pytestmark = pytest.mark.unit

RISING = [0.5 + h / 100 for h in range(24)]
FLAT = [1.0] * 24
# Night 20-08, day 08-20 (the 2027 tariff's windows).
NIGHT = [h >= 20 or h < 8 for h in range(24)]


def on_hours(states: list[bool]) -> list[int]:
    return [hour for hour, on in enumerate(states) if on]


def day_count(states: list[bool], night: list[bool] = NIGHT) -> int:
    return sum(on and not n for on, n in zip(states, night, strict=True))


def night_count(states: list[bool], night: list[bool] = NIGHT) -> int:
    return sum(on and n for on, n in zip(states, night, strict=True))


# WindowLimits -----------------------------------------------------------------


def test_no_limits_are_inactive() -> None:
    assert not WindowLimits().active
    assert WindowLimits(day_min=1).active
    assert WindowLimits(night_max=12).active


def test_min_above_max_is_rejected() -> None:
    with pytest.raises(ValueError):
        WindowLimits(day_min=5, day_max=4)


# Cheapest hours ---------------------------------------------------------------


@pytest.mark.parametrize("spread", [0.0, 0.5, 1.0])
def test_without_limits_it_is_the_whole_day_scheduler(spread: float) -> None:
    result = cheapest_hours_in_windows(RISING, NIGHT, 6, spread, WindowLimits())
    assert result.hours == cheapest_hours(RISING, 6, spread)
    assert result.warnings == ()


def test_day_minimum_is_taken_first_then_the_cheapest_fill() -> None:
    # 12 hours in total, at least 5 in the day window (the card's example).
    # Rising prices: the 12 cheapest hours are 00-11, only 4 of them (08-11)
    # in the day window; the minimum swaps night hour 07 for day hour 12.
    result = cheapest_hours_in_windows(RISING, NIGHT, 12, 0.0, WindowLimits(day_min=5))
    assert day_count(result.hours) == 5
    assert night_count(result.hours) == 7
    assert on_hours(result.hours) == [0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12]
    assert result.warnings == ()


def test_day_maximum_caps_the_day_window() -> None:
    # Falling prices make the day the cheapest part; cap it at 4 hours.
    falling = list(reversed(RISING))
    result = cheapest_hours_in_windows(falling, NIGHT, 10, 0.0, WindowLimits(day_max=4))
    assert day_count(result.hours) == 4
    assert night_count(result.hours) == 6
    assert on_hours(result.hours) == [6, 7, 16, 17, 18, 19, 20, 21, 22, 23]


def test_minimums_above_the_total_win_and_warn() -> None:
    result = cheapest_hours_in_windows(
        RISING, NIGHT, 4, 0.0, WindowLimits(day_min=3, night_min=3)
    )
    assert day_count(result.hours) == 3
    assert night_count(result.hours) == 3
    assert result.warnings == ("minimums_exceed_total",)


def test_caps_below_the_total_win_and_warn() -> None:
    result = cheapest_hours_in_windows(
        RISING, NIGHT, 12, 0.0, WindowLimits(day_max=2, night_max=3)
    )
    assert sum(result.hours) == 5
    assert result.warnings == ("caps_below_total",)


def test_minimum_above_the_window_size_warns_and_fills_the_window() -> None:
    # Night 22-06 is 8 hours long; a minimum of 10 cannot fit.
    night = [h >= 22 or h < 6 for h in range(24)]
    result = cheapest_hours_in_windows(
        RISING, night, 8, 0.0, WindowLimits(night_min=10)
    )
    assert night_count(result.hours, night) == 8
    assert "minimum_exceeds_window" in result.warnings


def test_spread_applies_inside_each_window() -> None:
    # Flat prices, spread 1: 3 day hours evenly over 08-20 and 3 night hours
    # evenly over 20-08, each window on its own.
    result = cheapest_hours_in_windows(
        FLAT, NIGHT, 6, 1.0, WindowLimits(day_min=3, night_min=3)
    )
    assert on_hours(result.hours) == [0, 4, 8, 12, 16, 20]
    day = [h for h in on_hours(result.hours) if not NIGHT[h]]
    assert day == [8, 12, 16]


def test_ties_go_to_the_earlier_hour() -> None:
    result = cheapest_hours_in_windows(FLAT, NIGHT, 3, 0.0, WindowLimits(day_min=1))
    assert on_hours(result.hours) == [0, 1, 8]


def test_empty_day_has_no_schedule() -> None:
    result = cheapest_hours_in_windows([], [], 6, 0.5, WindowLimits(day_min=2))
    assert result.hours == []


def test_window_can_be_empty() -> None:
    # NightStart == NightEnd: no night hours; a night maximum changes nothing.
    no_night = [False] * 24
    result = cheapest_hours_in_windows(
        RISING, no_night, 4, 0.0, WindowLimits(night_max=2)
    )
    assert on_hours(result.hours) == [0, 1, 2, 3]


def brute_force(
    prices: list[float],
    night: list[bool],
    n: int,
    limits: WindowLimits,
) -> float:
    """Cheapest cost meeting the window limits (spread 0, feasible input)."""
    best = None
    for combo in itertools.combinations(range(len(prices)), n):
        states = [h in combo for h in range(len(prices))]
        d, k = day_count(states, night), night_count(states, night)
        if d < limits.day_min or k < limits.night_min:
            continue
        if limits.day_max is not None and d > limits.day_max:
            continue
        if limits.night_max is not None and k > limits.night_max:
            continue
        cost = sum(prices[h] for h in combo)
        best = cost if best is None else min(best, cost)
    assert best is not None
    return best


@pytest.mark.parametrize("seed", range(6))
def test_result_is_optimal_against_brute_force(seed: int) -> None:
    # Short 10-hour "days" keep the brute force small.
    import random

    rng = random.Random(seed)
    prices = [round(rng.uniform(0.2, 2.0), 2) for _ in range(10)]
    night = [h < 3 or h >= 8 for h in range(10)]
    limits = WindowLimits(day_min=2, day_max=4, night_max=3)
    result = cheapest_hours_in_windows(prices, night, 5, 0.0, limits)
    cost = sum(p for p, on in zip(prices, result.hours, strict=True) if on)
    assert sum(result.hours) == 5
    assert cost == pytest.approx(brute_force(prices, night, 5, limits))


def test_spread_limit_holds_inside_each_window() -> None:
    result = cheapest_hours_in_windows(
        RISING, NIGHT, 8, 1.0, WindowLimits(day_min=4, night_min=4)
    )
    day = [on for on, n in zip(result.hours, NIGHT, strict=True) if not n]
    night = [on for on, n in zip(result.hours, NIGHT, strict=True) if n]
    # 4 of 12 hours evenly: no break longer than 2 inside the window.
    assert longest_break(day) <= 2
    assert longest_break(night) <= 2


# Price limit ------------------------------------------------------------------


def test_enforce_adds_the_cheapest_hours_to_meet_a_minimum() -> None:
    states = [h < 4 for h in range(24)]  # 4 night hours on
    result = enforce_window_limits(RISING, NIGHT, states, WindowLimits(day_min=2))
    assert on_hours(result.hours) == [0, 1, 2, 3, 8, 9]
    assert result.warnings == ()


def test_enforce_drops_the_dearest_hours_to_meet_a_maximum() -> None:
    states = [True] * 24
    result = enforce_window_limits(RISING, NIGHT, states, WindowLimits(day_max=4))
    assert [h for h in on_hours(result.hours) if not NIGHT[h]] == [8, 9, 10, 11]
    assert night_count(result.hours) == 12


def test_enforce_ties_drop_the_later_and_add_the_earlier_hour() -> None:
    states = [False] * 24
    result = enforce_window_limits(FLAT, NIGHT, states, WindowLimits(night_min=2))
    assert on_hours(result.hours) == [0, 1]
    all_on = [True] * 24
    result = enforce_window_limits(FLAT, NIGHT, all_on, WindowLimits(night_max=10))
    kept = [h for h in on_hours(result.hours) if NIGHT[h]]
    assert kept == [*range(8), 20, 21]


def test_enforce_without_limits_changes_nothing() -> None:
    states = [h % 3 == 0 for h in range(24)]
    assert enforce_window_limits(RISING, NIGHT, states, WindowLimits()).hours == (
        states
    )


def test_enforce_minimum_above_window_warns() -> None:
    night = [h >= 22 or h < 6 for h in range(24)]
    result = enforce_window_limits(
        RISING, night, [False] * 24, WindowLimits(night_min=9)
    )
    assert night_count(result.hours, night) == 8
    assert result.warnings == ("minimum_exceeds_window",)
