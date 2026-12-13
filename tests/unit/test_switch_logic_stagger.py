"""The global Stagger setting in the switch logic (PDS-092).

`plan_appliances` is the one planner the switches and the UI API both call.
With Stagger off (the default) it is exactly `plan_day` per appliance.
"""

from datetime import date
from typing import Any
from unittest.mock import patch

import pytest

from price_driven_switch.backend.scheduler import MovedHour
from price_driven_switch.backend.switch_logic import (
    StaggerConfig,
    plan_appliances,
    plan_day,
    set_price_only_based_states,
    stagger_config,
)

pytestmark = pytest.mark.unit

FLAT = [1.0] * 24
RISING = [0.5 + h / 100 for h in range(24)]
NIGHT = [h < 6 or h >= 22 for h in range(24)]
DAY = date(2026, 12, 7)


def settings(**section: Any) -> dict[str, Any]:
    return {
        "Appliances": {
            "Boiler": {"Setpoint": 0.5, "Power": 1.5, "Priority": 3},
            "Tank": {
                "Setpoint": 1.0,
                "Power": 1.0,
                "Priority": 2,
                "Mode": "cheapest_hours",
                "HoursPerDay": 8,
                "Spread": 0.0,
            },
            "Floor": {
                "Setpoint": 1.0,
                "Power": 1.0,
                "Priority": 1,
                "Mode": "cheapest_hours",
                "HoursPerDay": 8,
                "Spread": 0.3,
                "NightMinHours": 2,
            },
        },
        "Settings": {"MaxPower": 2.0, "Timezone": "Europe/Oslo"} | section,
    }


def test_stagger_config_defaults_off() -> None:
    assert stagger_config(settings()) is None
    assert stagger_config(settings(Stagger=False)) is None


def test_stagger_config_cap_is_max_power_minus_baseline() -> None:
    on = settings(Stagger=True, StaggerTolerance=0.2, BaselineKw=0.5)
    assert stagger_config(on) == StaggerConfig(cap_kw=1.5, tolerance=0.2)
    # Power limiting off: no cap.
    off = settings(Stagger=True, MaxPower=0.0)
    assert stagger_config(off) == StaggerConfig(cap_kw=None, tolerance=0.05)


@pytest.mark.parametrize("prices", [FLAT, RISING, []])
@pytest.mark.parametrize("section", [{}, {"Stagger": False}])
def test_toggle_off_reproduces_todays_schedules(
    prices: list[float], section: dict
) -> None:
    config = settings(**section)
    forced = {"Tank": {3: "on"}}
    plans = plan_appliances(config, prices, NIGHT, forced)
    assert plans == {
        name: plan_day(appliance, prices, NIGHT)
        for name, appliance in config["Appliances"].items()
    }


@pytest.mark.parametrize("prices", [FLAT, RISING])
def test_toggle_off_live_states_match_the_per_appliance_planner(
    prices: list[float],
) -> None:
    for hour in range(24):
        missing = set_price_only_based_states(
            settings(), 0.6, today_prices=prices, hour_now=hour, today=DAY
        )
        off = set_price_only_based_states(
            settings(Stagger=False, StaggerTolerance=1.0),
            0.6,
            today_prices=prices,
            hour_now=hour,
            today=DAY,
        )
        assert missing.equals(off)


def two_tanks(**section: Any) -> dict[str, Any]:
    """Tank (priority 2) and Floor (1): 8 h each, the cheapest hours."""
    config = settings(**section)
    del config["Appliances"]["Boiler"]
    del config["Appliances"]["Floor"]["NightMinHours"]
    config["Appliances"]["Floor"]["Spread"] = 0.0
    return config


def test_stagger_on_alternates_the_cheapest_hours_appliances() -> None:
    config = two_tanks(Stagger=True)
    plans = plan_appliances(config, FLAT, NIGHT)
    tank = [h for h, on in enumerate(plans["Tank"].hours) if on]
    floor = [h for h, on in enumerate(plans["Floor"].hours) if on]
    assert tank == list(range(8))
    assert floor == list(range(8, 16))
    assert plans["Floor"].moved[0] == MovedHour(hour=0, avoided=("Tank",))

    states = [
        set_price_only_based_states(
            config, 0.6, today_prices=FLAT, hour_now=h, today=DAY
        )
        for h in (0, 8)
    ]
    assert [bool(s.at["Tank", "on"]) for s in states] == [True, False]
    assert [bool(s.at["Floor", "on"]) for s in states] == [False, True]


def test_stagger_counts_manual_overrides() -> None:
    config = two_tanks(Stagger=True)
    forced = {"Floor": dict.fromkeys(range(8), "on")}
    plans = plan_appliances(config, FLAT, NIGHT, forced)
    assert [h for h, on in enumerate(plans["Tank"].hours) if on] == list(range(8, 16))


def test_stagger_decision_logs_hours_and_moved_reason() -> None:
    config = two_tanks(Stagger=True)
    config["Appliances"] = {
        "Stagger Tank": config["Appliances"]["Tank"],
        "Stagger Floor": config["Appliances"]["Floor"],
    }
    with patch("price_driven_switch.backend.logging_utils.logger") as mock_logger:
        set_price_only_based_states(
            config, 0.6, today_prices=FLAT, hour_now=0, today=DAY
        )
    messages = [call.args[0] for call in mock_logger.info.call_args_list]
    floor = [m for m in messages if "Stagger Floor" in m and "[SCHEDULE]" in m]
    assert floor, messages
    assert "staggered" in floor[0]
    assert "hours 08, 09, 10, 11, 12, 13, 14, 15" in floor[0]
    assert "moved 00, 01" in floor[0]
    assert "to avoid overlap with Stagger Tank" in floor[0]
