"""Day-ahead prices spanning the 2027 grid-rent cutover (PDS-036)."""

from unittest.mock import patch

import pytest
from freezegun import freeze_time

from price_driven_switch.backend.prices import Prices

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


def _rent(with_rent: list[float], base: list[float]) -> list[float]:
    return [round(a - b, 4) for a, b in zip(with_rent, base, strict=True)]


@pytest.mark.unit
def test_prices_spanning_cutover_use_each_days_tariff(api_response_fixture) -> None:
    """On 31 Dec the day-ahead list covers 1 Jan: each day gets its own period."""
    settings = {
        "Settings": {
            "IncludeGridRent": True,
            "GridRent": {**LEGACY, "Periods": [PERIOD_2027]},
        }
    }
    with (
        patch(
            "price_driven_switch.backend.prices.load_settings_file",
            return_value=settings,
        ),
        freeze_time("2026-12-31 14:00:00"),
    ):
        prices = Prices(api_response_fixture)
        today_rent = _rent(prices.today_prices, prices._load_prices("today"))
        tomo_rent = _rent(prices.tomo_prices, prices._load_prices("tomorrow"))

    # 2026-12-31 (Thursday): old model, AprDec, night 22-06.
    assert today_rent == [0.4713] * 6 + [0.5986] * 16 + [0.4713] * 2
    # 2027-01-01 is a holiday: low rate all day in the new period.
    assert tomo_rent == [0.30] * 24


@pytest.mark.unit
def test_first_weekday_of_2027_uses_new_night_window(api_response_fixture) -> None:
    settings = {
        "Settings": {
            "IncludeGridRent": True,
            "GridRent": {**LEGACY, "Periods": [PERIOD_2027]},
        }
    }
    with (
        patch(
            "price_driven_switch.backend.prices.load_settings_file",
            return_value=settings,
        ),
        freeze_time("2027-01-04 09:00:00"),  # Monday
    ):
        prices = Prices(api_response_fixture)
        today_rent = _rent(prices.today_prices, prices._load_prices("today"))

    assert today_rent == [0.30] * 8 + [0.60] * 12 + [0.30] * 4
