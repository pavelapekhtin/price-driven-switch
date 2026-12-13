"""Stagger settings in settings.toml (PDS-092): validated, default off."""

from typing import Any

import pytest

from price_driven_switch.backend.configuration import Settings, validate_settings

pytestmark = pytest.mark.unit


def toml(**section: Any) -> dict[str, Any]:
    return {
        "Appliances": {"Boiler": {"Power": 1.5, "Priority": 1, "Setpoint": 0.5}},
        "Settings": {"MaxPower": 5.0, "Timezone": "Europe/Oslo"} | section,
    }


def test_stagger_defaults_off() -> None:
    settings = Settings(MaxPower=5.0, Timezone="Europe/Oslo")
    assert settings.Stagger is False
    assert settings.StaggerTolerance == 0.05
    assert settings.BaselineKw == 0.0


def test_stagger_settings_are_accepted() -> None:
    validate_settings(toml(Stagger=True, StaggerTolerance=0.3, BaselineKw=1.2))


@pytest.mark.parametrize(
    "section",
    [{"StaggerTolerance": -0.1}, {"StaggerTolerance": 1.5}, {"BaselineKw": -1.0}],
)
def test_stagger_settings_are_validated(section: dict) -> None:
    with pytest.raises(ValueError):
        validate_settings(toml(**section))
