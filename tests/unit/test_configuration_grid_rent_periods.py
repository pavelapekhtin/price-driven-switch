"""Settings support for date-effective grid-rent periods (PDS-036)."""

from copy import deepcopy

import pytest
import toml

from price_driven_switch.backend.configuration import (
    create_default_settings_if_none,
    default_settings_toml,
    ensure_grid_rent_settings,
    load_settings_file,
    validate_settings,
)

LEGACY = {
    "JanMar": {"Day": 50.94, "Night": 38.21},
    "AprDec": {"Day": 59.86, "Night": 47.13},
}
GRID_RENT_WITH_PERIODS = {
    **LEGACY,
    "Periods": [
        {
            "ValidFrom": "2027-01-01",
            "NightStart": 20,
            "NightEnd": 8,
            "JanMar": {"Day": 60.0, "Night": 30.0},
            "AprDec": {"Day": 60.0, "Night": 30.0},
        }
    ],
}


def _settings_with_grid_rent(grid_rent: dict) -> dict:
    return {
        "Appliances": {"Boiler": {"Power": 1.5, "Priority": 1, "Setpoint": 0.5}},
        "Settings": {
            "MaxPower": 0.0,
            "Timezone": "Europe/Oslo",
            "IncludeGridRent": True,
            "GridRent": deepcopy(grid_rent),
        },
    }


@pytest.mark.unit
def test_validate_settings_accepts_tariff_periods() -> None:
    assert validate_settings(_settings_with_grid_rent(GRID_RENT_WITH_PERIODS)) is None


@pytest.mark.unit
@pytest.mark.parametrize(
    ("key", "value"),
    [("NightStart", 24), ("NightEnd", -1), ("ValidFrom", "not-a-date")],
)
def test_validate_settings_rejects_bad_period(key: str, value: object) -> None:
    bad = deepcopy(GRID_RENT_WITH_PERIODS)
    bad["Periods"][0][key] = value
    with pytest.raises(ValueError):
        validate_settings(_settings_with_grid_rent(bad))


@pytest.mark.unit
def test_ensure_grid_rent_settings_keeps_periods() -> None:
    result = ensure_grid_rent_settings(_settings_with_grid_rent(GRID_RENT_WITH_PERIODS))
    assert result["Settings"]["GridRent"] == GRID_RENT_WITH_PERIODS


@pytest.mark.unit
def test_legacy_flat_settings_file_loads_unchanged(tmp_path) -> None:
    """An existing flat settings.toml still loads; no period is injected."""
    path = tmp_path / "settings.toml"
    path.write_text(toml.dumps(_settings_with_grid_rent(LEGACY)))

    create_default_settings_if_none(str(path))
    loaded = load_settings_file(str(path))

    assert loaded["Settings"]["GridRent"] == LEGACY


@pytest.mark.unit
def test_settings_file_with_periods_round_trips(tmp_path) -> None:
    path = tmp_path / "settings.toml"
    path.write_text(toml.dumps(_settings_with_grid_rent(GRID_RENT_WITH_PERIODS)))

    loaded = load_settings_file(str(path))

    assert loaded["Settings"]["GridRent"] == GRID_RENT_WITH_PERIODS


@pytest.mark.unit
def test_default_settings_for_new_installs_include_2027_period() -> None:
    grid_rent = default_settings_toml["Settings"]["GridRent"]
    assert grid_rent["Periods"] == GRID_RENT_WITH_PERIODS["Periods"]
    assert validate_settings(deepcopy(default_settings_toml)) is None
