import threading
import time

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


def test_limit_and_record_serialises_concurrent_calls(monkeypatch) -> None:
    """Concurrent /api/ and /appliance/{name} requests must not interleave."""
    active = 0
    max_active = 0
    counter_lock = threading.Lock()

    def slow_limit_power(*, switch_states, power_limit, prev_states, power_now):
        nonlocal active, max_active
        with counter_lock:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.02)
        with counter_lock:
            active -= 1
        return switch_states

    monkeypatch.setattr(services, "limit_power", slow_limit_power)
    state = AppState()

    def call(log_start: bool) -> None:
        services.limit_and_record(
            price_states(), SETTINGS, state, FakeTibber(9100), log_start=log_start
        )

    threads = [threading.Thread(target=call, args=(i % 2 == 0,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert max_active == 1


def test_limit_and_record_does_not_mutate_earlier_result() -> None:
    """A later call must not rewrite a frame an earlier request already holds."""
    state = AppState()
    # Over the limit -> everything switched off and recorded as previous states.
    first = services.limit_and_record(
        price_states(), SETTINGS, state, FakeTibber(9100), log_start=True
    )
    snapshot = first.copy()

    # Under the limit with a valid previous state -> the reserve branch flips
    # appliances back on in the previous-states frame.
    second = services.limit_and_record(
        price_states(), SETTINGS, state, FakeTibber(100), log_start=False
    )

    pd.testing.assert_frame_equal(first, snapshot)
    assert second is not first
    assert state.previous_switch_states is second


def test_limit_and_record_feeds_the_history_recorder() -> None:
    """PDS-039: the decision after power limiting is what history records."""
    state = AppState()
    services.limit_and_record(
        price_states(), SETTINGS, state, FakeTibber(9100), log_start=False
    )
    entries = {name: d for (_, name), d in state.history.decisions.items()}
    assert {name: (d.on, d.count) for name, d in entries.items()} == {
        "Boiler 1": (0, 1),
        "Boiler 2": (0, 1),
        "Floor": (0, 1),
    }
    assert entries["Boiler 1"].power_kw == 1.5
