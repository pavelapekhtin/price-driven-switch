"""Appliance modes in the switch logic (PDS-070)."""

from datetime import date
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


# Day/night window limits (PDS-051) -------------------------------------------

# Base tariff: night 22-06, day 06-22.
GRID = {
    "JanMar": {"Day": 0.0, "Night": 0.0},
    "AprDec": {"Day": 0.0, "Night": 0.0},
}
DAY = date(2026, 12, 8)


def windowed(tank: dict[str, Any]) -> dict[str, Any]:
    data = settings(tank)
    data["Settings"]["GridRent"] = GRID
    return data


def tank_hours(data: dict[str, Any], prices: list[float]) -> list[int]:
    return [
        h
        for h in range(24)
        if bool(
            set_price_only_based_states(
                data, 0.0, today_prices=prices, hour_now=h, today=DAY
            ).at["Tank", "on"]
        )
    ]


def test_cheapest_hours_meets_a_day_minimum() -> None:
    # The 3 cheapest hours are night 00-02; at least 2 must fall in day 06-22.
    data = windowed(CHEAPEST | {"DayMinHours": 2})
    assert tank_hours(data, RISING) == [0, 6, 7]


def test_price_limit_meets_a_day_minimum_and_a_night_maximum() -> None:
    # Setpoint 0.1: hours 00-02 by offset (rising prices). Night max 1 keeps 00;
    # day min 2 adds the cheapest day hours 06 and 07.
    data = windowed({"Setpoint": 0.1, "DayMinHours": 2, "NightMaxHours": 1})
    assert tank_hours(data, RISING) == [0, 6, 7]


def test_price_limit_with_limits_but_no_prices_uses_the_setpoint() -> None:
    data = windowed({"DayMinHours": 2})
    result = set_price_only_based_states(data, 0.4, today_prices=[])
    assert result["on"].tolist() == [True, True]


def test_window_schedule_is_logged_with_limits_and_warnings() -> None:
    data = windowed(CHEAPEST | {"DayMinHours": 2, "NightMinHours": 2})
    with patch("price_driven_switch.backend.logging_utils.logger") as mock_logger:
        set_price_only_based_states(
            data, 0.0, today_prices=RISING, hour_now=0, today=DAY
        )
    messages = [call.args[0] for call in mock_logger.info.call_args_list]
    schedule = [m for m in messages if m.startswith("[SCHEDULE]")]
    assert schedule, messages
    assert "day 2-" in schedule[0]
    assert "minimums_exceed_total" in schedule[0]


def test_limit_power_trims_window_limited_appliances() -> None:
    # Setpoint 0 would leave Tank off at 06; the day minimum turns it on.
    data = windowed({"Setpoint": 0.0, "DayMinHours": 2})
    states = set_price_only_based_states(
        data, 0.5, today_prices=RISING, hour_now=6, today=DAY
    )
    assert states["on"].tolist() == [True, True]
    limited = limit_power(
        switch_states=states, power_limit=3.0, power_now=3500, prev_states=states.copy()
    )
    assert limited["on"].tolist() == [True, False]
