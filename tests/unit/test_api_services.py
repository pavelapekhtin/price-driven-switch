import pandas as pd
import pytest
from fastapi import HTTPException

from price_driven_switch.api import services
from price_driven_switch.api.state import AppState

pytestmark = pytest.mark.unit

SETTINGS = {
    "Appliances": {
        "Boiler 1": {"Setpoint": 1, "Power": 1.5, "Priority": 3},
        "Boiler 2": {"Setpoint": 1, "Power": 1.0, "Priority": 2},
        "Floor": {"Setpoint": 1, "Power": 0.8, "Priority": 1},
    },
    "Settings": {"MaxPower": 1.0},
}


class FakeTibber:
    def __init__(self, power_reading: int) -> None:
        self.power_reading = power_reading


def price_states() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Setpoint": [1, 1, 1],
            "Power": [1.5, 1.0, 0.8],
            "Priority": [3, 2, 1],
            "on": [True, True, True],
        },
        index=pd.Index(["Boiler 1", "Boiler 2", "Floor"], name="Appliance"),
    )


def test_to_on_status_dict() -> None:
    df = price_states()
    df.loc["Boiler 2", "on"] = False
    assert services.create_on_status_dict(df) == {
        "Boiler 1": 1,
        "Boiler 2": 0,
        "Floor": 1,
    }


def test_url_safe_name_roundtrip() -> None:
    assert services.appliance_name_to_url_safe("Bathroom Floor") == "Bathroom_Floor"
    assert services.url_safe_to_appliance_name("Bathroom_Floor") == "Bathroom Floor"
    assert services.appliance_names(SETTINGS) == ["Boiler 1", "Boiler 2", "Floor"]


def test_individual_state_raises_404() -> None:
    df = price_states()
    assert services.get_individual_appliance_state("Floor", df) == 1
    with pytest.raises(HTTPException) as exc_info:
        services.get_individual_appliance_state("Nope", df)
    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Appliance 'Nope' not found"


def test_compute_limited_states_updates_state() -> None:
    state = AppState()
    limited = services.limit_and_record(
        price_states(), SETTINGS, state, FakeTibber(9100), log_start=True
    )
    assert services.create_on_status_dict(limited) == {
        "Boiler 1": 0,
        "Boiler 2": 0,
        "Floor": 0,
    }
    assert state.previous_switch_states is limited

    # No Tibber connection -> power 0 -> price-only states pass through.
    passthrough = services.limit_and_record(
        price_states(), SETTINGS, state, None, log_start=False
    )
    assert services.create_on_status_dict(passthrough) == {
        "Boiler 1": 1,
        "Boiler 2": 1,
        "Floor": 1,
    }
    assert state.previous_switch_states is passthrough
