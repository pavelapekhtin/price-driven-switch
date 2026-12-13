"""Capacity tariff (kapasitetsledd) model and pure functions (PDS-050).

BKK bills a monthly step from the average of the three highest hours on three
different days of the month. Assumption (not stated by BKK): an average of
exactly a step's upper bound falls in that (lower) step, so 5.0 kW is step 2
and 10.0 kW is step 3.
"""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from price_driven_switch.backend.capacity import (
    BKK_2026,
    BKK_2027,
    CapacityConfig,
    CapacityPeriod,
    capacity_config,
    free_level,
    month_peaks,
    peak_average,
    period_for,
    projected_hour_kw,
    soft_cap_kw,
    step_above,
    step_below,
    step_for,
)

pytestmark = pytest.mark.unit

OSLO = ZoneInfo("Europe/Oslo")


def local(*args: int) -> datetime:
    return datetime(*args, tzinfo=OSLO).astimezone(UTC)


# Tariff config


def test_defaults_are_off_with_bkk_2026_and_2027_tables() -> None:
    config = CapacityConfig()
    assert config.ProtectCapacityStep is False
    assert config.MarginKw == 1.0
    assert [p.ValidFrom for p in config.Periods] == [
        date(2026, 1, 1),
        date(2027, 1, 1),
    ]
    assert [s.PricePerMonth for s in BKK_2026.Steps] == [
        155,
        250,
        415,
        600,
        770,
        940,
        1800,
        2650,
        3500,
        6900,
    ]
    assert [s.PricePerMonth for s in BKK_2027.Steps] == [
        200,
        325,
        550,
        1000,
        1350,
        1700,
        2050,
        3975,
        5950,
        9000,
    ]
    assert [s.UpToKw for s in BKK_2027.Steps] == [
        2,
        5,
        10,
        15,
        20,
        25,
        50,
        75,
        100,
        None,
    ]
    assert (BKK_2027.Peaks, BKK_2027.OnePerDay) == (3, True)


def test_settings_without_a_capacity_section_get_the_defaults() -> None:
    settings = {"Settings": {"MaxPower": 10.0, "Timezone": "Europe/Oslo"}}
    assert capacity_config(settings) == CapacityConfig()


def test_settings_section_is_read() -> None:
    settings = {
        "Settings": {
            "Capacity": {
                "ProtectCapacityStep": True,
                "MarginKw": 0.5,
                "Periods": [
                    {
                        "ValidFrom": date(2026, 1, 1),
                        "Peaks": 2,
                        "OnePerDay": False,
                        "Steps": [
                            {"UpToKw": 5, "PricePerMonth": 100},
                            {"PricePerMonth": 200},
                        ],
                    }
                ],
            }
        }
    }
    config = capacity_config(settings)
    assert config.ProtectCapacityStep is True
    assert config.MarginKw == 0.5
    assert config.Periods[0].Peaks == 2


@pytest.mark.parametrize(
    "steps",
    [
        [],
        [{"UpToKw": 5, "PricePerMonth": 1}, {"UpToKw": 5, "PricePerMonth": 2}],
        [{"UpToKw": 10, "PricePerMonth": 1}, {"UpToKw": 5, "PricePerMonth": 2}],
        [{"PricePerMonth": 1}, {"UpToKw": 5, "PricePerMonth": 2}],
    ],
)
def test_steps_must_rise_and_only_the_last_is_open(steps: list) -> None:
    with pytest.raises(ValidationError):
        CapacityPeriod(ValidFrom=date(2026, 1, 1), Steps=steps)


def test_period_switches_to_the_2027_table_on_new_year() -> None:
    config = CapacityConfig()
    assert period_for(config, date(2026, 12, 31)) == BKK_2026
    assert period_for(config, date(2027, 1, 1)) == BKK_2027
    assert period_for(config, date(2025, 12, 31)) is None


# Steps


@pytest.mark.parametrize(
    ("kw", "index"),
    [
        (0.0, 1),
        (2.0, 1),
        (2.01, 2),
        (4.99, 2),
        (5.0, 2),  # exactly the bound: the lower step (assumption)
        (5.01, 3),
        (9.99, 3),
        (10.0, 3),  # exactly the bound: the lower step (assumption)
        (10.01, 4),
        (100.0, 9),
        (150.0, 10),
    ],
)
def test_step_for_boundaries(kw: float, index: int) -> None:
    assert step_for(BKK_2027.Steps, kw).index == index


def test_step_details_and_neighbours() -> None:
    step = step_for(BKK_2027.Steps, 9.03)
    assert (step.lower_kw, step.upper_kw, step.price_per_month) == (5, 10, 550)
    above = step_above(BKK_2027.Steps, step)
    below = step_below(BKK_2027.Steps, step)
    assert above is not None and below is not None
    assert above.price_per_month - step.price_per_month == 450
    assert step.price_per_month - below.price_per_month == 225
    top = step_for(BKK_2027.Steps, 500.0)
    assert top.upper_kw is None
    assert step_above(BKK_2027.Steps, top) is None
    assert step_below(BKK_2027.Steps, step_for(BKK_2027.Steps, 1.0)) is None


# Peaks


def hours(day: date, values: list[float | None]) -> list[tuple[datetime, float | None]]:
    start = datetime(day.year, day.month, day.day, tzinfo=OSLO)
    return [
        ((start + timedelta(hours=h)).astimezone(UTC), v) for h, v in enumerate(values)
    ]


def test_one_peak_per_day_three_highest_days_averaged() -> None:
    data = (
        hours(date(2026, 11, 2), [9.0, 9.5, 1.0])  # one day counts once
        + hours(date(2026, 11, 3), [8.0])
        + hours(date(2026, 11, 4), [7.0])
        + hours(date(2026, 11, 5), [2.0])
    )
    peaks = month_peaks(data, OSLO, count=3, one_per_day=True)
    assert [(p.day, p.kw) for p in peaks] == [
        (date(2026, 11, 2), 9.5),
        (date(2026, 11, 3), 8.0),
        (date(2026, 11, 4), 7.0),
    ]
    assert peaks[0].start == local(2026, 11, 2, 1)
    assert peak_average(peaks) == pytest.approx(8.1666, abs=1e-3)


def test_without_the_day_rule_the_top_hours_count() -> None:
    data = hours(date(2026, 11, 2), [9.0, 9.5, 1.0]) + hours(date(2026, 11, 3), [8.0])
    peaks = month_peaks(data, OSLO, count=3, one_per_day=False)
    assert [p.kw for p in peaks] == [9.5, 9.0, 8.0]


def test_fewer_than_three_days_average_what_exists() -> None:
    data = hours(date(2026, 11, 2), [4.0]) + hours(date(2026, 11, 3), [6.0])
    peaks = month_peaks(data, OSLO, count=3, one_per_day=True)
    assert len(peaks) == 2
    assert peak_average(peaks) == 5.0
    assert peak_average([]) is None


def test_missing_hours_are_skipped() -> None:
    data = hours(date(2026, 11, 2), [None, 3.0, None]) + hours(
        date(2026, 11, 3), [None]
    )
    peaks = month_peaks(data, OSLO, count=3, one_per_day=True)
    assert [(p.day, p.kw) for p in peaks] == [(date(2026, 11, 2), 3.0)]


def test_dst_days_group_by_local_date() -> None:
    # 25-hour autumn day: both 02:00 hours belong to 25 October.
    autumn = datetime(2026, 10, 25, tzinfo=OSLO).astimezone(UTC)
    data = [(autumn + timedelta(hours=h), 1.0) for h in range(25)]
    data[3] = (data[3][0], 6.0)  # the second 02:00 (UTC 01:00)
    # The first hour of the next day stays on 26 October.
    data.append((autumn + timedelta(hours=25), 5.0))
    peaks = month_peaks(data, OSLO, count=3, one_per_day=True)
    assert [(p.day, p.kw) for p in peaks] == [
        (date(2026, 10, 25), 6.0),
        (date(2026, 10, 26), 5.0),
    ]
    # 23-hour spring day: all hours on 29 March.
    spring = datetime(2026, 3, 29, tzinfo=OSLO).astimezone(UTC)
    data = [(spring + timedelta(hours=h), float(h)) for h in range(23)]
    peaks = month_peaks(data, OSLO, count=3, one_per_day=True)
    assert [(p.day, p.kw) for p in peaks] == [(date(2026, 3, 29), 22.0)]


# Control helpers


def test_free_level_with_one_peak_per_day() -> None:
    today = date(2026, 11, 10)
    data = (
        hours(date(2026, 11, 2), [9.0])
        + hours(date(2026, 11, 3), [8.0])
        + hours(date(2026, 11, 4), [7.0])
        + hours(date(2026, 11, 5), [6.0])
    )
    # Today below the third-highest other day: the third day sets the level.
    assert free_level(data + hours(today, [3.0]), OSLO, today, 3, True) == 7.0
    # Today's own peak so far is free to repeat.
    assert free_level(data + hours(today, [7.5]), OSLO, today, 3, True) == 7.5
    # Fewer than three other days: every hour above today's peak counts.
    few = hours(date(2026, 11, 2), [9.0]) + hours(today, [2.0])
    assert free_level(few, OSLO, today, 3, True) == 2.0
    assert free_level([], OSLO, today, 3, True) == 0.0


def test_free_level_without_the_day_rule() -> None:
    today = date(2026, 11, 10)
    data = hours(date(2026, 11, 2), [9.0, 8.0]) + hours(today, [7.0, 1.0])
    assert free_level(data, OSLO, today, 3, False) == 7.0
    assert free_level(data, OSLO, today, 5, False) == 0.0


def test_projected_hour_blends_the_mean_so_far_with_power_now() -> None:
    assert projected_hour_kw(None, 0.0, 4.0) == 4.0
    assert projected_hour_kw(2.0, 0.5, 4.0) == 3.0
    assert projected_hour_kw(2.0, 1.0, 4.0) == 2.0
    # A missing mean counts as the power now.
    assert projected_hour_kw(None, 0.5, 4.0) == 4.0


def test_soft_cap_is_the_step_boundary_minus_margin() -> None:
    assert soft_cap_kw(step_for(BKK_2027.Steps, 9.03), 1.0) == 9.0
    assert soft_cap_kw(step_for(BKK_2027.Steps, 1.0), 5.0) == 0.0
    assert soft_cap_kw(step_for(BKK_2027.Steps, 500.0), 1.0) is None
