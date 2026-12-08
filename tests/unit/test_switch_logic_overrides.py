"""Manual hour overrides in the switch logic (PDS-052).

Order: the mode's rule (setpoint or scheduler) first, then overrides replace
the automatic value, then `limit_power` runs last and may still trim a
forced-on appliance.
"""

from typing import Any

import pytest

from price_driven_switch.backend.switch_logic import (
    limit_power,
    set_price_only_based_states,
)

pytestmark = pytest.mark.unit

RISING = [0.5 + h / 100 for h in range(24)]
CHEAPEST = {"Mode": "cheapest_hours", "HoursPerDay": 3, "Spread": 0.0}


def settings(tank: dict[str, Any]) -> dict[str, Any]:
    return {
        "Appliances": {
            "Boiler": {"Setpoint": 0.5, "Power": 1.5, "Priority": 2},
            "Tank": {"Setpoint": 1.0, "Power": 2.0, "Priority": 1} | tank,
        },
        "Settings": {"MaxPower": 3.0, "Timezone": "Europe/Oslo"},
    }


def test_price_limit_forced_on_and_off() -> None:
    # Offset 0.6: Boiler (0.5) is off by its setpoint, Tank (1.0) on.
    result = set_price_only_based_states(
        settings({}),
        0.6,
        hour_now=10,
        overrides={"Boiler": {10: "on"}, "Tank": {10: "off"}},
    )
    assert result["on"].tolist() == [True, False]


def test_override_for_another_hour_changes_nothing() -> None:
    result = set_price_only_based_states(
        settings({}), 0.6, hour_now=10, overrides={"Boiler": {11: "on"}}
    )
    assert result["on"].tolist() == [False, True]


@pytest.mark.parametrize(("hour", "forced", "on"), [(1, "off", False), (5, "on", True)])
def test_cheapest_hours_forced(hour: int, forced: str, on: bool) -> None:
    # The scheduler picks hours 0-2; the override replaces its value.
    result = set_price_only_based_states(
        settings(CHEAPEST),
        0.0,
        today_prices=RISING,
        hour_now=hour,
        overrides={"Tank": {hour: forced}},
    )
    assert bool(result.at["Tank", "on"]) is on


def test_cheapest_hours_forced_on_without_prices() -> None:
    result = set_price_only_based_states(
        settings(CHEAPEST), 0.0, hour_now=4, overrides={"Tank": {4: "on"}}
    )
    assert bool(result.at["Tank", "on"]) is True


def test_unknown_appliance_override_is_ignored() -> None:
    result = set_price_only_based_states(
        settings({}), 0.6, hour_now=10, overrides={"Sauna": {10: "on"}}
    )
    assert result["on"].tolist() == [False, True]


def test_power_limiting_trims_a_forced_on_hour() -> None:
    states = set_price_only_based_states(
        settings(CHEAPEST),
        0.0,
        today_prices=RISING,
        hour_now=5,
        overrides={"Tank": {5: "on"}},
    )
    assert states["on"].tolist() == [True, True]
    limited = limit_power(
        switch_states=states,
        power_limit=3.0,
        power_now=3500,
        prev_states=states.copy(),
    )
    # Tank (priority 1) is forced on, but power limiting wins.
    assert limited["on"].tolist() == [True, False]
