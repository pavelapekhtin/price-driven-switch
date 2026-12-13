"""Joint (staggered) scheduling of cheapest_hours appliances (PDS-092).

`stagger_schedules` places appliances one after another, highest Priority
first (ties by name), each with the exact single-appliance solver over its
prices plus an overlap penalty: an hour where the appliance would push the
known load over the cap costs up to `tolerance` x the day's price range more,
and any overlap breaks exact price ties.
"""

import pytest

from price_driven_switch.backend.scheduler import (
    FixedLoad,
    MovedHour,
    StaggerAppliance,
    WindowLimits,
    cheapest_hours_in_windows,
    stagger_schedules,
)

pytestmark = pytest.mark.unit

FLAT = [1.0] * 24
RISING = [0.5 + h / 100 for h in range(24)]
DAYTIME = [h < 6 or h >= 22 for h in range(24)]  # a 22-06 night window


def on_hours(hours: list[bool]) -> list[int]:
    return [h for h, on in enumerate(hours) if on]


def appliance(name: str, **fields: object) -> StaggerAppliance:
    base: dict = {
        "power_kw": 1.0,
        "priority": 1,
        "hours_per_day": 12,
        "spread": 0.0,
    }
    return StaggerAppliance(name=name, **(base | fields))  # type: ignore[arg-type]


def test_flat_day_two_identical_appliances_get_disjoint_hours() -> None:
    result = stagger_schedules(
        FLAT, [False] * 24, [appliance("A"), appliance("B")], cap_kw=1.5
    )
    a, b = on_hours(result["A"].hours), on_hours(result["B"].hours)
    assert len(a) == len(b) == 12
    assert not set(a) & set(b)
    assert result["A"].warnings == result["B"].warnings == ()


def test_flat_day_without_a_cap_still_alternates() -> None:
    # Power limiting off (no cap): any overlap counts.
    result = stagger_schedules(FLAT, [False] * 24, [appliance("A"), appliance("B")])
    assert not set(on_hours(result["A"].hours)) & set(on_hours(result["B"].hours))


def test_cheapest_hours_win_over_overlap_outside_the_tolerance() -> None:
    pair = [appliance("A", hours_per_day=3), appliance("B", hours_per_day=3)]
    # Hour 3 is 3 øre dearer than hour 0; the day's range is 23 øre, so a
    # 5 % tolerance (1.15 øre) does not make them equal.
    result = stagger_schedules(RISING, [False] * 24, pair, cap_kw=1.5, tolerance=0.05)
    assert on_hours(result["A"].hours) == [0, 1, 2]
    assert on_hours(result["B"].hours) == [0, 1, 2]
    # Both run together above the cap: reported, not raised.
    assert "over_cap" in result["A"].warnings + result["B"].warnings


def test_hours_within_the_tolerance_are_treated_as_equal() -> None:
    pair = [appliance("A", hours_per_day=3), appliance("B", hours_per_day=3)]
    result = stagger_schedules(RISING, [False] * 24, pair, cap_kw=1.5, tolerance=0.5)
    a, b = on_hours(result["A"].hours), on_hours(result["B"].hours)
    assert sorted(a + b) == [0, 1, 2, 3, 4, 5]
    assert result["A"].warnings == result["B"].warnings == ()


def test_under_the_cap_overlap_only_breaks_exact_ties() -> None:
    # Both fit under the cap together: price decides, as without stagger.
    pair = [appliance("A", hours_per_day=3), appliance("B", hours_per_day=3)]
    result = stagger_schedules(RISING, [False] * 24, pair, cap_kw=5.0, tolerance=0.5)
    assert on_hours(result["A"].hours) == on_hours(result["B"].hours) == [0, 1, 2]


def test_hours_per_day_and_window_limits_are_honoured() -> None:
    limits = WindowLimits(night_min=4, day_max=2)
    group = [
        appliance("A", hours_per_day=6, limits=limits),
        appliance("B", hours_per_day=6, limits=limits),
        appliance("C", hours_per_day=6, limits=limits),
    ]
    result = stagger_schedules(FLAT, DAYTIME, group, cap_kw=1.0, tolerance=1.0)
    for name in "ABC":
        hours = result[name].hours
        assert sum(hours) == 6
        assert sum(on for on, n in zip(hours, DAYTIME, strict=True) if n) >= 4
        assert sum(on for on, n in zip(hours, DAYTIME, strict=True) if not n) <= 2


def test_infeasible_cap_degrades_and_reports() -> None:
    # One appliance alone is above the cap in every hour.
    group = [appliance("A", power_kw=2.0), appliance("B", power_kw=2.0)]
    result = stagger_schedules(FLAT, [False] * 24, group, cap_kw=1.0, tolerance=1.0)
    for name in "AB":
        assert sum(result[name].hours) == 12
        assert "over_cap" in result[name].warnings
    # A cap at or below zero (baseline above the budget) does not raise either.
    result = stagger_schedules(FLAT, [False] * 24, group, cap_kw=-1.0)
    assert sum(result["A"].hours) == 12


def test_same_input_same_output_and_order_does_not_matter() -> None:
    group = [
        appliance("Boiler", hours_per_day=8),
        appliance("Floor", hours_per_day=5, power_kw=0.8),
        appliance("Tank", hours_per_day=10, spread=0.6),
    ]
    first = stagger_schedules(RISING, DAYTIME, group, cap_kw=1.5, tolerance=0.3)
    again = stagger_schedules(RISING, DAYTIME, group, cap_kw=1.5, tolerance=0.3)
    reverse = stagger_schedules(
        RISING, DAYTIME, list(reversed(group)), cap_kw=1.5, tolerance=0.3
    )
    assert first == again == reverse


def test_priority_decides_who_keeps_the_contested_hours() -> None:
    hi_a = [appliance("A", priority=2), appliance("B", priority=1)]
    result = stagger_schedules(FLAT, [False] * 24, hi_a, cap_kw=1.5)
    assert on_hours(result["A"].hours) == list(range(12))
    assert on_hours(result["B"].hours) == list(range(12, 24))

    hi_b = [appliance("A", priority=1), appliance("B", priority=2)]
    result = stagger_schedules(FLAT, [False] * 24, hi_b, cap_kw=1.5)
    assert on_hours(result["B"].hours) == list(range(12))
    assert on_hours(result["A"].hours) == list(range(12, 24))


def test_moved_hours_name_the_appliance_they_avoid() -> None:
    group = [appliance("Boiler 1", priority=2), appliance("Tank", priority=1)]
    result = stagger_schedules(FLAT, [False] * 24, group, cap_kw=1.5)
    assert result["Boiler 1"].moved == ()
    assert result["Tank"].moved == tuple(
        MovedHour(hour=h, avoided=("Boiler 1",)) for h in range(12)
    )


@pytest.mark.parametrize(
    ("prices", "fields"),
    [
        (RISING, {"hours_per_day": 5, "spread": 0.0}),
        (RISING, {"hours_per_day": 7, "spread": 1.0}),
        (FLAT, {"hours_per_day": 12, "spread": 0.5}),
        (RISING, {"hours_per_day": 24}),
        (RISING, {"hours_per_day": 6, "limits": WindowLimits(night_min=3)}),
    ],
)
def test_a_lone_appliance_gets_its_solo_schedule(prices: list, fields: dict) -> None:
    lone = appliance("A", **fields)
    result = stagger_schedules(prices, DAYTIME, [lone], cap_kw=0.5, tolerance=1.0)
    solo = cheapest_hours_in_windows(
        prices, DAYTIME, lone.hours_per_day, lone.spread, lone.limits
    )
    assert result["A"].hours == solo.hours
    assert result["A"].moved == ()


def test_forced_hours_are_fixed_first_and_counted() -> None:
    # A is forced on in the first 12 hours; B (higher priority) avoids them.
    forced = tuple((h, True) for h in range(12))
    group = [
        appliance("A", priority=1, forced=forced),
        appliance("B", priority=2),
    ]
    result = stagger_schedules(FLAT, [False] * 24, group, cap_kw=1.5)
    assert on_hours(result["B"].hours) == list(range(12, 24))
    assert result["B"].moved[0] == MovedHour(hour=0, avoided=("A",))


def test_fixed_load_from_price_limit_appliances_is_counted() -> None:
    boiler = FixedLoad(
        name="Boiler", power_kw=1.0, hours=tuple(h < 6 for h in range(24))
    )
    result = stagger_schedules(
        FLAT,
        [False] * 24,
        [appliance("Tank", hours_per_day=6)],
        cap_kw=1.5,
        fixed=[boiler],
    )
    assert on_hours(result["Tank"].hours) == list(range(6, 12))
    assert result["Tank"].moved[0].avoided == ("Boiler",)


def test_empty_day_gives_empty_schedules() -> None:
    result = stagger_schedules([], [], [appliance("A")], cap_kw=1.0)
    assert result["A"].hours == []
