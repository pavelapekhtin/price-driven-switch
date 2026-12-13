"""Capacity tariff settings in settings.toml (PDS-050): optional, default off."""

from datetime import date
from typing import Any

import pytest
import toml as toml_lib

from price_driven_switch.backend.capacity import CapacityConfig
from price_driven_switch.backend.configuration import Settings, validate_settings

pytestmark = pytest.mark.unit


def toml(**section: Any) -> dict[str, Any]:
    return {
        "Appliances": {"Boiler": {"Power": 1.5, "Priority": 1, "Setpoint": 0.5}},
        "Settings": {"MaxPower": 5.0, "Timezone": "Europe/Oslo"} | section,
    }


def test_capacity_defaults_off() -> None:
    settings = Settings(MaxPower=5.0, Timezone="Europe/Oslo")
    assert settings.Capacity == CapacityConfig()
    assert settings.Capacity.ProtectCapacityStep is False


def test_existing_settings_file_loads_unchanged() -> None:
    with open("tests/fixtures/settings_test.toml", encoding="utf-8") as file:
        data = toml_lib.load(file)
    validate_settings(data)


def test_capacity_section_round_trips_through_toml() -> None:
    capacity = {
        "ProtectCapacityStep": True,
        "MarginKw": 0.5,
        "Periods": [
            {
                "ValidFrom": date(2027, 1, 1),
                "Peaks": 3,
                "OnePerDay": True,
                "Steps": [
                    {"UpToKw": 5.0, "PricePerMonth": 325.0},
                    {"PricePerMonth": 550.0},
                ],
            }
        ],
    }
    data = toml_lib.loads(toml_lib.dumps(toml(Capacity=capacity)))
    validate_settings(data)


@pytest.mark.parametrize(
    "capacity",
    [
        {"MarginKw": -1.0},
        {"Periods": [{"ValidFrom": date(2027, 1, 1), "Steps": []}]},
    ],
)
def test_capacity_settings_are_validated(capacity: dict) -> None:
    with pytest.raises(ValueError):
        validate_settings(toml(Capacity=capacity))
