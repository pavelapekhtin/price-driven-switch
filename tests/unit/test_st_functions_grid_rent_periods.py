"""Settings-page helpers for editing grid-rent tariff periods (PDS-036)."""

from datetime import date

import pytest

from price_driven_switch.frontend.st_functions import (
    describe_grid_rent,
    grid_rent_periods_from_rows,
    grid_rent_periods_to_rows,
    update_grid_rent_settings,
)

PERIOD_2027 = {
    "ValidFrom": "2027-01-01",
    "NightStart": 20,
    "NightEnd": 8,
    "JanMar": {"Day": 60.0, "Night": 30.0},
    "AprDec": {"Day": 60.0, "Night": 30.0},
}
ROW_2027 = {
    "Valid from": date(2027, 1, 1),
    "Night start (h)": 20,
    "Night end (h)": 8,
    "Jan-Mar day": 60.0,
    "Jan-Mar night": 30.0,
    "Apr-Dec day": 60.0,
    "Apr-Dec night": 30.0,
}


@pytest.mark.unit
def test_periods_to_rows() -> None:
    assert grid_rent_periods_to_rows([PERIOD_2027]) == [ROW_2027]


@pytest.mark.unit
def test_rows_to_periods_round_trip_and_sorted() -> None:
    later = {**ROW_2027, "Valid from": date(2028, 1, 1)}
    periods = grid_rent_periods_from_rows([later, ROW_2027])
    assert periods[0] == PERIOD_2027
    assert periods[1]["ValidFrom"] == "2028-01-01"


@pytest.mark.unit
def test_rows_without_valid_from_are_dropped() -> None:
    empty = dict.fromkeys(ROW_2027)
    assert grid_rent_periods_from_rows([ROW_2027, empty]) == [PERIOD_2027]


@pytest.mark.unit
def test_rows_accept_iso_strings_and_missing_night_hours() -> None:
    row = {**ROW_2027, "Valid from": "2027-01-01", "Night start (h)": None}
    (period,) = grid_rent_periods_from_rows([row])
    assert period["ValidFrom"] == "2027-01-01"
    assert period["NightStart"] == 22


@pytest.mark.unit
def test_update_grid_rent_settings_keeps_existing_periods() -> None:
    original = {
        "Settings": {
            "GridRent": {
                "JanMar": {"Day": 1.0, "Night": 1.0},
                "AprDec": {"Day": 1.0, "Night": 1.0},
                "Periods": [PERIOD_2027],
            }
        }
    }
    result = update_grid_rent_settings(original, True, 50.94, 38.21, 59.86, 47.13)
    assert result["Settings"]["GridRent"]["Periods"] == [PERIOD_2027]
    assert result["Settings"]["GridRent"]["JanMar"] == {"Day": 50.94, "Night": 38.21}


@pytest.mark.unit
def test_update_grid_rent_settings_replaces_periods_when_given() -> None:
    original = {"Settings": {"GridRent": {"Periods": [PERIOD_2027]}}}
    result = update_grid_rent_settings(original, True, 1, 1, 1, 1, periods=[])
    assert "Periods" not in result["Settings"]["GridRent"]


GRID_RENT = {
    "JanMar": {"Day": 50.94, "Night": 38.21},
    "AprDec": {"Day": 59.86, "Night": 47.13},
    "Periods": [PERIOD_2027],
}


@pytest.mark.unit
def test_describe_grid_rent_before_cutover_uses_base_tariff() -> None:
    text = describe_grid_rent(date(2026, 12, 31), GRID_RENT)
    assert text == (
        "Grid rent 2026-12-31: base tariff, night 22:00-06:00, "
        "day 59.86 / night 47.13 øre/kWh"
    )


@pytest.mark.unit
def test_describe_grid_rent_after_cutover_uses_period() -> None:
    text = describe_grid_rent(date(2027, 1, 1), GRID_RENT)
    assert text == (
        "Grid rent 2027-01-01: tariff from 2027-01-01, night 20:00-08:00, "
        "day 60.00 / night 30.00 øre/kWh"
    )
