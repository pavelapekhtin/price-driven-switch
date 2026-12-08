"""Date-effective grid-rent tariff periods (PDS-036)."""

from datetime import date, datetime

import pytest

from price_driven_switch.backend.grid_rent import (
    add_grid_rent_to_prices,
    get_active_tariff,
    get_grid_rent_rate,
    is_night_time,
    night_window_hours,
)

LEGACY = {
    "JanMar": {"Day": 50.94, "Night": 38.21},
    "AprDec": {"Day": 59.86, "Night": 47.13},
}

PERIOD_2027 = {
    "ValidFrom": "2027-01-01",
    "NightStart": 20,
    "NightEnd": 8,
    "JanMar": {"Day": 60.0, "Night": 30.0},
    "AprDec": {"Day": 60.0, "Night": 30.0},
}


def config_with_periods(*periods: dict) -> dict:
    return {**LEGACY, "Periods": list(periods)}


@pytest.mark.unit
class TestNightWindow:
    def test_default_window_is_22_to_06(self) -> None:
        assert [h for h in range(24) if is_night_time(h)] == [
            0,
            1,
            2,
            3,
            4,
            5,
            22,
            23,
        ]

    def test_wrapping_window_20_to_08(self) -> None:
        night = [h for h in range(24) if is_night_time(h, 20, 8)]
        assert night == [0, 1, 2, 3, 4, 5, 6, 7, 20, 21, 22, 23]

    def test_non_wrapping_window(self) -> None:
        night = [h for h in range(24) if is_night_time(h, 1, 5)]
        assert night == [1, 2, 3, 4]


@pytest.mark.unit
class TestActiveTariff:
    def test_legacy_flat_config_is_the_only_period(self) -> None:
        tariff = get_active_tariff(datetime(2027, 6, 1, 12), LEGACY)
        assert tariff["ValidFrom"] is None
        assert (tariff["NightStart"], tariff["NightEnd"]) == (22, 6)
        assert tariff["AprDec"] == LEGACY["AprDec"]

    def test_before_valid_from_uses_legacy(self) -> None:
        tariff = get_active_tariff(
            datetime(2026, 12, 31, 23), config_with_periods(PERIOD_2027)
        )
        assert tariff["ValidFrom"] is None

    def test_on_valid_from_uses_period(self) -> None:
        tariff = get_active_tariff(
            datetime(2027, 1, 1, 0), config_with_periods(PERIOD_2027)
        )
        assert tariff["ValidFrom"] == date(2027, 1, 1)
        assert (tariff["NightStart"], tariff["NightEnd"]) == (20, 8)

    def test_latest_started_period_wins_regardless_of_order(self) -> None:
        later = {**PERIOD_2027, "ValidFrom": "2028-01-01"}
        cfg = config_with_periods(later, PERIOD_2027)
        assert get_active_tariff(datetime(2027, 7, 1), cfg)["ValidFrom"] == date(
            2027, 1, 1
        )
        assert get_active_tariff(datetime(2028, 7, 1), cfg)["ValidFrom"] == date(
            2028, 1, 1
        )

    def test_valid_from_accepts_toml_date_objects(self) -> None:
        period = {**PERIOD_2027, "ValidFrom": date(2027, 1, 1)}
        tariff = get_active_tariff(datetime(2027, 1, 4), config_with_periods(period))
        assert tariff["ValidFrom"] == date(2027, 1, 1)

    def test_period_without_night_window_defaults_to_22_06(self) -> None:
        period = {k: v for k, v in PERIOD_2027.items() if not k.startswith("Night")}
        tariff = get_active_tariff(datetime(2027, 1, 4), config_with_periods(period))
        assert (tariff["NightStart"], tariff["NightEnd"]) == (22, 6)


@pytest.mark.unit
class TestRegressionBefore2027:
    """Dates before the 2027 period must price exactly as the flat model did."""

    @pytest.mark.parametrize(
        "moment",
        [
            datetime(2026, 1, 5, 12),  # weekday day, JanMar
            datetime(2026, 1, 5, 23),  # weekday night, JanMar
            datetime(2026, 6, 3, 7),  # weekday 07:00, AprDec (day in old model)
            datetime(2026, 6, 3, 20),  # weekday 20:00, AprDec (day in old model)
            datetime(2026, 6, 6, 12),  # Saturday
            datetime(2026, 12, 31, 23),  # last hour before cutover
        ],
    )
    def test_rate_identical_with_and_without_periods(self, moment: datetime) -> None:
        assert get_grid_rent_rate(
            moment, config_with_periods(PERIOD_2027)
        ) == get_grid_rent_rate(moment, LEGACY)

    def test_expected_legacy_values(self) -> None:
        cfg = config_with_periods(PERIOD_2027)
        assert get_grid_rent_rate(datetime(2026, 1, 5, 12), cfg) == 50.94
        assert get_grid_rent_rate(datetime(2026, 1, 5, 23), cfg) == 38.21
        assert get_grid_rent_rate(datetime(2026, 6, 3, 7), cfg) == 59.86
        assert get_grid_rent_rate(datetime(2026, 6, 3, 20), cfg) == 59.86
        assert get_grid_rent_rate(datetime(2026, 12, 31, 23), cfg) == 47.13

    def test_whole_day_list_identical_before_cutover(self) -> None:
        prices = [1.0] * 24
        day = datetime(2026, 12, 30)
        assert add_grid_rent_to_prices(
            prices, day, config_with_periods(PERIOD_2027)
        ) == add_grid_rent_to_prices(prices, day, LEGACY)


@pytest.mark.unit
class TestCutoverBoundaries:
    cfg = config_with_periods(PERIOD_2027)

    def test_new_year_boundary(self) -> None:
        # 2026-12-31 is a Thursday: 23:00 is night in the old model (AprDec).
        assert get_grid_rent_rate(datetime(2026, 12, 31, 23), self.cfg) == 47.13
        # 2027-01-01 is a holiday: low rate all day in the new period.
        assert get_grid_rent_rate(datetime(2027, 1, 1, 0), self.cfg) == 30.0
        assert get_grid_rent_rate(datetime(2027, 1, 1, 12), self.cfg) == 30.0

    def test_evening_edge_19_20(self) -> None:
        monday = datetime(2027, 1, 4)
        assert get_grid_rent_rate(monday.replace(hour=19), self.cfg) == 60.0
        assert get_grid_rent_rate(monday.replace(hour=20), self.cfg) == 30.0

    def test_morning_edge_07_08(self) -> None:
        monday = datetime(2027, 1, 4)
        assert get_grid_rent_rate(monday.replace(hour=7), self.cfg) == 30.0
        assert get_grid_rent_rate(monday.replace(hour=8), self.cfg) == 60.0

    def test_weekend_stays_low_all_day(self) -> None:
        saturday = datetime(2027, 1, 9, 12)
        assert get_grid_rent_rate(saturday, self.cfg) == 30.0

    def test_same_rate_in_both_seasons(self) -> None:
        assert get_grid_rent_rate(datetime(2027, 6, 2, 12), self.cfg) == 60.0
        assert get_grid_rent_rate(datetime(2027, 6, 2, 21), self.cfg) == 30.0

    def test_weekday_list_2027(self) -> None:
        result = add_grid_rent_to_prices([0.0] * 24, datetime(2027, 1, 4), self.cfg)
        expected = [0.30] * 8 + [0.60] * 12 + [0.30] * 4
        assert result == pytest.approx(expected)


@pytest.mark.unit
def test_night_window_hours_follow_the_active_tariff() -> None:
    config = config_with_periods(PERIOD_2027)
    # Before the period: base tariff, night 22-06.
    assert night_window_hours(date(2026, 12, 8), config) == [
        h >= 22 or h < 6 for h in range(24)
    ]
    # From 2027: night 20-08. A Saturday keeps the clock window (the weekend
    # night rate does not move the scheduling windows).
    assert night_window_hours(date(2027, 1, 9), config) == [
        h >= 20 or h < 8 for h in range(24)
    ]
    assert len(night_window_hours(date(2027, 1, 9), config, hours=23)) == 23
