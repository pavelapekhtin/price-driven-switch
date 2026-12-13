"""Pure aggregation over the consumption history (PDS-039)."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from price_driven_switch.backend.history_stats import (
    MonthPeaks,
    Peak,
    ProfileCell,
    baseline_hours,
    monthly_peaks,
    monthly_realtime_max_kw,
    percentile,
    weekday_hour_profile,
)
from price_driven_switch.backend.history_store import (
    ApplianceHour,
    ConsumptionHour,
    RealtimeHour,
    local_day_hour_starts,
)

pytestmark = pytest.mark.unit

OSLO = ZoneInfo("Europe/Oslo")


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def local(*args: int) -> datetime:
    return datetime(*args, tzinfo=OSLO).astimezone(UTC)


def test_percentile_interpolates_linearly() -> None:
    values = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert percentile(values, 50) == 3.0
    assert percentile(values, 90) == pytest.approx(4.6)
    assert percentile(values, 100) == 5.0
    assert percentile([7.0], 95) == 7.0


def test_percentile_of_nothing_raises() -> None:
    with pytest.raises(ValueError):
        percentile([], 50)


def test_profile_buckets_by_local_weekday_and_hour() -> None:
    # Mondays 2026-11-30 and 2026-12-07, 14:00 local (13:00Z in winter).
    hours = [(local(2026, 11, 30, 14), 2.0), (local(2026, 12, 7, 14), 4.0)]
    cells = weekday_hour_profile(hours, OSLO)
    assert cells == [
        ProfileCell(
            weekday=0,
            hour=14,
            samples=2,
            mean_kw=3.0,
            median_kw=3.0,
            p90_kw=pytest.approx(3.8),
            p95_kw=pytest.approx(3.9),
            max_kw=4.0,
        )
    ]


def test_profile_uses_local_time_across_the_summer_offset() -> None:
    # 14:00 local is 12:00Z in summer and 13:00Z in winter: same bucket.
    hours = [(local(2026, 6, 1, 14), 1.0), (local(2026, 12, 7, 14), 3.0)]
    (cell,) = weekday_hour_profile(hours, OSLO)
    assert (cell.weekday, cell.hour, cell.samples) == (0, 14, 2)


def test_profile_on_dst_days_has_no_phantom_or_lost_hours() -> None:
    spring = local_day_hour_starts(date(2026, 3, 29), OSLO)  # Sunday, 23 h
    autumn = local_day_hour_starts(date(2026, 10, 25), OSLO)  # Sunday, 25 h
    cells = weekday_hour_profile([(s, 1.0) for s in spring + autumn], OSLO)
    by_hour = {cell.hour: cell.samples for cell in cells}
    assert sum(by_hour.values()) == 48
    # 02:00 is missing in spring and repeated in autumn: two samples, both autumn.
    assert by_hour[2] == 2
    assert by_hour[3] == 2
    assert all(cell.weekday == 6 for cell in cells)


def test_profile_of_no_data_is_empty() -> None:
    assert weekday_hour_profile([], OSLO) == []


def test_baseline_subtracts_nominal_power_of_appliances_that_were_on() -> None:
    start = utc(2026, 12, 7, 13)
    consumption = [ConsumptionHour(start, 3.0, None)]
    appliances = [
        ApplianceHour(start, "Boiler", 1.0, 6, 1.5),
        ApplianceHour(start, "Floor", 0.5, 6, 0.8),
        ApplianceHour(start, "Heater", 0.0, 6, 2.0),
    ]
    assert baseline_hours(consumption, appliances) == [(start, pytest.approx(1.1))]


def test_baseline_skips_hours_without_appliance_records() -> None:
    # Offline hours: we do not know what was on, so no baseline (not 'all off').
    recorded, offline = utc(2026, 12, 7, 13), utc(2026, 12, 7, 14)
    consumption = [
        ConsumptionHour(recorded, 2.0, None),
        ConsumptionHour(offline, 5.0, None),
    ]
    appliances = [ApplianceHour(recorded, "Boiler", 0.0, 3, 1.5)]
    assert baseline_hours(consumption, appliances) == [(recorded, 2.0)]


def test_baseline_never_goes_negative() -> None:
    start = utc(2026, 12, 7, 13)
    got = baseline_hours(
        [ConsumptionHour(start, 0.5, None)],
        [ApplianceHour(start, "Boiler", 1.0, 1, 1.5)],
    )
    assert got == [(start, 0.0)]


def test_monthly_peaks_take_the_top_hour_of_distinct_days() -> None:
    hours = [
        (local(2026, 11, 2, 7), 6.0),
        (local(2026, 11, 2, 8), 5.5),  # same day as the 6.0: not counted
        (local(2026, 11, 3, 18), 5.0),
        (local(2026, 11, 4, 18), 4.0),
        (local(2026, 11, 5, 18), 3.0),
        (local(2026, 12, 1, 0), 2.0),  # local December, 23:00Z in November
    ]
    got = monthly_peaks(hours, OSLO, top=3)
    assert got == [
        MonthPeaks(
            month="2026-11",
            peaks=[
                Peak(local(2026, 11, 2, 7), 6.0),
                Peak(local(2026, 11, 3, 18), 5.0),
                Peak(local(2026, 11, 4, 18), 4.0),
            ],
            mean_top_kw=5.0,
        ),
        MonthPeaks(
            month="2026-12",
            peaks=[Peak(local(2026, 12, 1, 0), 2.0)],
            mean_top_kw=2.0,
        ),
    ]


def test_monthly_peaks_tolerate_gaps() -> None:
    start = local(2026, 11, 1, 0)
    # Only every third day recorded: fewer peaks, nothing invented.
    hours = [(start + timedelta(days=3 * i), 1.0 + i) for i in range(2)]
    (month,) = monthly_peaks(hours, OSLO, top=3)
    assert [p.kw for p in month.peaks] == [2.0, 1.0]


def test_monthly_realtime_max_in_kw_by_local_month() -> None:
    rows = [
        RealtimeHour(local(2026, 11, 3, 18), 7200.0, 3000.0, 300),
        RealtimeHour(local(2026, 11, 4, 18), 8100.0, 3000.0, 300),
        RealtimeHour(local(2026, 12, 1, 0), 2000.0, 1000.0, 300),
    ]
    assert monthly_realtime_max_kw(rows, OSLO) == {"2026-11": 8.1, "2026-12": 2.0}
