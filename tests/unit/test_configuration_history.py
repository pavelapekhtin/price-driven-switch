"""History settings in settings.toml (PDS-039)."""

import pytest

from price_driven_switch.backend.configuration import Settings, validate_settings

pytestmark = pytest.mark.unit


def settings(**extra: object) -> dict:
    return {
        "Appliances": {"Boiler": {"Power": 1.5, "Priority": 1, "Setpoint": 0.5}},
        "Settings": {"MaxPower": 0.0, "Timezone": "Europe/Oslo", **extra},
    }


def test_history_defaults_to_recording_with_13_months() -> None:
    parsed = Settings(MaxPower=0.0, Timezone="Europe/Oslo")
    assert parsed.HistoryRecording is True
    assert parsed.HistoryRetentionMonths == 13


def test_history_settings_validate() -> None:
    validate_settings(settings(HistoryRecording=False, HistoryRetentionMonths=6))


@pytest.mark.parametrize("months", [0, 121])
def test_retention_out_of_range_is_rejected(months: int) -> None:
    with pytest.raises(ValueError):
        validate_settings(settings(HistoryRetentionMonths=months))
