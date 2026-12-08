"""Appliance modes in the switch logic (PDS-070)."""

from typing import Any
from unittest.mock import patch

import pandas as pd
import pytest

from price_driven_switch.backend.logging_utils import SwitchLogger
from price_driven_switch.backend.switch_logic import (
    limit_power,
    set_price_only_based_states,
)

pytestmark = pytest.mark.unit

# Prices rise all day: the 3 cheapest hours are 0-2; evenly spread, 0, 8, 16.
RISING = [0.5 + h / 100 for h in range(24)]


def settings(tank: dict[str, Any]) -> dict[str, Any]:
    return {
        "Appliances": {
            "Boiler": {"Setpoint": 0.5, "Power": 1.5, "Priority": 2},
            "Tank": {"Setpoint": 1.0, "Power": 2.0, "Priority": 1} | tank,
        },
        "Settings": {"MaxPower": 3.0, "Timezone": "Europe/Oslo"},
    }


CHEAPEST = {"Mode": "cheapest_hours", "HoursPerDay": 3, "Spread": 0.0}


def test_old_settings_are_unchanged_without_prices() -> None:
    result = set_price_only_based_states(settings({}), 0.4)
    assert list(result.columns) == ["Setpoint", "Power", "Priority", "on"]
    assert result["on"].tolist() == [True, True]


def test_price_limit_ignores_prices_and_hour() -> None:
    result = set_price_only_based_states(
        settings({"Mode": "price_limit"}), 0.6, today_prices=RISING, hour_now=0
    )
    # Setpoint rule only: Boiler 0.5 < 0.6 off, Tank 1.0 on.
    assert result["on"].tolist() == [False, True]


@pytest.mark.parametrize(("hour", "on"), [(0, True), (2, True), (3, False)])
def test_cheapest_hours_follows_the_schedule(hour: int, on: bool) -> None:
    # Offset 0 would put Tank on by its Setpoint; the mode replaces that rule.
    result = set_price_only_based_states(
        settings(CHEAPEST), 0.0, today_prices=RISING, hour_now=hour
    )
    assert bool(result.at["Tank", "on"]) is on
    assert bool(result.at["Boiler", "on"]) is True


def test_cheapest_hours_uses_the_spread() -> None:
    spread = CHEAPEST | {"Spread": 1.0}
    states = [
        bool(
            set_price_only_based_states(
                settings(spread), 0.0, today_prices=RISING, hour_now=h
            ).at["Tank", "on"]
        )
        for h in range(24)
    ]
    assert [h for h, on in enumerate(states) if on] == [0, 8, 16]


def test_cheapest_hours_without_prices_is_off() -> None:
    result = set_price_only_based_states(settings(CHEAPEST), 0.0, today_prices=[])
    assert bool(result.at["Tank", "on"]) is False


def test_limit_power_trims_cheapest_hours_appliances() -> None:
    states = set_price_only_based_states(
        settings(CHEAPEST), 0.0, today_prices=RISING, hour_now=1
    )
    assert states["on"].tolist() == [True, True]
    limited = limit_power(
        switch_states=states,
        power_limit=3.0,
        power_now=3500,
        prev_states=states.copy(),
    )
    # Tank has priority 1, so it goes first; that frees enough power.
    assert limited["on"].tolist() == [True, False]


def test_schedule_is_logged_with_mode_and_hours() -> None:
    with patch("price_driven_switch.backend.logging_utils.logger") as mock_logger:
        set_price_only_based_states(
            settings(CHEAPEST | {"Spread": 1.0}),
            0.0,
            today_prices=RISING,
            hour_now=8,
        )
    messages = [call.args[0] for call in mock_logger.info.call_args_list]
    schedule = [m for m in messages if m.startswith("[SCHEDULE]")]
    assert schedule, messages
    assert "Tank" in schedule[0]
    assert "cheapest_hours" in schedule[0]
    assert "3 h/day" in schedule[0]
    assert "00, 08, 16" in schedule[0]
    assert "ON" in schedule[0]


def test_schedule_log_only_when_hours_change() -> None:
    switch_logger = SwitchLogger()
    with patch("price_driven_switch.backend.logging_utils.logger") as mock_logger:
        switch_logger.log_cheapest_hours_schedule("Tank", 3, 0.0, [0, 1, 2], True)
        switch_logger.log_cheapest_hours_schedule("Tank", 3, 0.0, [0, 1, 2], True)
        assert mock_logger.info.call_count == 1
        switch_logger.log_cheapest_hours_schedule("Tank", 3, 0.0, [0, 1, 2], False)
        assert mock_logger.info.call_count == 2
        switch_logger.log_cheapest_hours_schedule("Tank", 3, 0.5, [0, 8, 16], False)
        assert mock_logger.info.call_count == 3


def test_returned_frame_keeps_the_mode_column() -> None:
    result = set_price_only_based_states(
        settings(CHEAPEST), 0.0, today_prices=RISING, hour_now=0
    )
    assert isinstance(result, pd.DataFrame)
    assert result.at["Tank", "Mode"] == "cheapest_hours"
