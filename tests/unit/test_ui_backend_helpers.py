"""Backend helpers added for the /api/ui/ endpoints (PDS-055)."""

import json
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from freezegun import freeze_time

from price_driven_switch.api import services
from price_driven_switch.api.state import AppState
from price_driven_switch.backend import configuration
from price_driven_switch.backend.price_file import PriceFile
from price_driven_switch.backend.prices import Prices
from price_driven_switch.backend.tibber_connection import TibberRealtimeConnection

pytestmark = pytest.mark.unit

SPOT_TODAY = [0.5 + h / 100 for h in range(24)]
API_DICT = {
    "data": {
        "viewer": {
            "homes": [
                {
                    "currentSubscription": {
                        "priceInfo": {
                            "today": [{"total": p} for p in SPOT_TODAY],
                            "tomorrow": [],
                        }
                    }
                }
            ]
        }
    }
}


def settings(**overrides: object) -> dict:
    base: dict = {
        "Appliances": {"Floor": {"Setpoint": 0.5, "Power": 0.8, "Priority": 1}},
        "Settings": {
            "MaxPower": 1.0,
            "Timezone": "Europe/Oslo",
            "IncludeGridRent": False,
            "GridRent": {
                "JanMar": {"Day": 50.0, "Night": 40.0},
                "AprDec": {"Day": 60.0, "Night": 30.0},
            },
        },
    }
    base["Settings"].update(overrides)
    return base


def test_prices_accepts_settings_and_exposes_spot_and_energy() -> None:
    prices = Prices(API_DICT, settings=settings())
    assert prices.spot_prices("today") == SPOT_TODAY
    assert prices.spot_prices("tomorrow") == []
    assert prices.energy_prices("today") == SPOT_TODAY
    assert prices.today_prices == SPOT_TODAY


def test_energy_prices_follow_norgespris() -> None:
    prices = Prices(API_DICT, settings=settings(UseNorgespris=True, NorgesprisRate=40))
    # Pinned off DST eves: Norgespris has one price per real hour of the day.
    with freeze_time("2026-12-07 10:00"):
        assert prices.energy_prices("tomorrow") == [0.4] * 24
    # Spot stays what Tibber published, whatever the source.
    assert prices.spot_prices("tomorrow") == []


def test_hour_offsets_match_offset_now() -> None:
    prices = Prices(API_DICT, settings=settings())
    offsets = Prices.hour_offsets(SPOT_TODAY)
    # Strictly rising prices: hour h is position h.
    assert offsets == [h / 23 for h in range(24)]
    with freeze_time("2026-12-07 14:10"):
        assert prices.offset_now == offsets[14]


def test_price_file_cached_reads_without_fetching(tmp_path: Path) -> None:
    path = tmp_path / "prices.json"
    file = PriceFile(path=str(path))
    assert file.cached() == (None, {})
    path.write_text(json.dumps({"timestamp": "2026-12-07 13:25", "api_response": {}}))
    assert file.cached() == (datetime(2026, 12, 7, 13, 25), {})


def test_save_settings_now_writes_immediately(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    data = settings()
    data["Settings"]["MaxPower"] = 7.5
    configuration.save_settings_now(data, str(path))
    assert configuration.load_settings_file(str(path))["Settings"]["MaxPower"] == 7.5


def test_save_settings_now_rejects_invalid(tmp_path: Path) -> None:
    path = tmp_path / "settings.toml"
    data = settings()
    data["Appliances"]["Floor"]["Setpoint"] = 3
    with pytest.raises(ValueError):
        configuration.save_settings_now(data, str(path))
    assert not path.exists()


def test_realtime_callback_records_reading_time() -> None:
    connection = TibberRealtimeConnection("token")
    assert connection.last_reading_at is None
    with freeze_time("2026-12-07 10:00:05"):
        connection._update_callback({"data": {"liveMeasurement": {"power": 1234}}})
    assert connection.power_reading == 1234
    assert connection.last_reading_at == datetime(2026, 12, 7, 10, 0, 5)


class FakeTibber:
    def __init__(self, power_reading: int) -> None:
        self.power_reading = power_reading


def price_states() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Setpoint": [1, 1],
            "Power": [1.5, 0.8],
            "Priority": [2, 1],
            "on": [True, True],
        },
        index=pd.Index(["Boiler", "Floor"], name="Appliance"),
    )


def test_limit_and_record_stores_decision_time_and_limiting_event() -> None:
    state = AppState()
    assert state.last_decision_at is None
    assert state.last_limiting_event is None
    with freeze_time("2026-12-07 10:00:00"):
        services.limit_and_record(
            price_states(), settings(), state, FakeTibber(500), log_start=False
        )
    assert state.last_decision_at == datetime(2026, 12, 7, 10)
    assert state.last_limiting_event is None

    with freeze_time("2026-12-07 10:01:00"):
        services.limit_and_record(
            price_states(), settings(), state, FakeTibber(9100), log_start=False
        )
    event = state.last_limiting_event
    assert event is not None
    assert event.at == datetime(2026, 12, 7, 10, 1)
    assert event.power_w == 9100
    assert event.budget_kw == 1.0
    assert sorted(event.held_off) == ["Boiler", "Floor"]
