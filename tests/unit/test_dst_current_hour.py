"""The current hour on DST days indexes the day's price list by position (PDS-073).

2027-03-28 has 23 hours (spring forward), 2026-10-25 has 25 (fall back), in
Europe/Oslo. At 03:30 the price list position is 2 and 4 respectively, not 3.
"""

from datetime import datetime
from typing import Any

import pandas as pd
import pytest
from freezegun import freeze_time

from price_driven_switch.api import ui_services
from price_driven_switch.api.state import AppState
from price_driven_switch.backend.prices import Prices
from price_driven_switch.backend.switch_logic import (
    DayPlan,
    set_price_only_based_states,
)

pytestmark = pytest.mark.unit

SPRING = "2027-03-28"
FALL = "2026-10-25"
# (date, hours in the day, position of 03:30 in the price list)
DST_DAYS = [(SPRING, 23, 2), (FALL, 25, 4)]


def cheapest_at(position: int, hours: int) -> list[float]:
    """Rising prices with one clearly cheapest hour at `position`."""
    prices = [1.0 + h / 100 for h in range(hours)]
    prices[position] = 0.1
    return prices


def settings() -> dict[str, Any]:
    return {
        "Appliances": {
            "Tank": {
                "Setpoint": 1.0,
                "Power": 2.0,
                "Priority": 1,
                "Mode": "cheapest_hours",
                "HoursPerDay": 1,
                "Spread": 0.0,
            }
        },
        "Settings": {
            "MaxPower": 3.0,
            "Timezone": "Europe/Oslo",
            "IncludeGridRent": False,
        },
    }


def api_dict(today: list[float]) -> dict:
    price_info = {"today": [{"total": p} for p in today], "tomorrow": []}
    home = {"currentSubscription": {"priceInfo": price_info}}
    return {"data": {"viewer": {"homes": [home]}}}


@pytest.mark.parametrize(("day", "hours", "position"), DST_DAYS)
def test_cheapest_hour_is_on_at_its_position_after_the_change(
    day: str, hours: int, position: int
) -> None:
    prices = cheapest_at(position, hours)
    with freeze_time(f"{day} 03:30"):
        result = set_price_only_based_states(settings(), 0.0, today_prices=prices)
    assert bool(result.at["Tank", "on"]) is True


@pytest.mark.parametrize(("day", "hours", "position"), DST_DAYS)
def test_clock_hour_three_is_not_the_cheapest_slot(
    day: str, hours: int, position: int
) -> None:
    # The price at clock-hour index 3 is the cheapest one; at 03:30 it is past.
    prices = cheapest_at(3, hours)
    with freeze_time(f"{day} 03:30"):
        result = set_price_only_based_states(settings(), 0.0, today_prices=prices)
    assert bool(result.at["Tank", "on"]) is False


@pytest.mark.parametrize(("day", "hours", "position"), DST_DAYS)
def test_prices_now_use_the_position_in_the_list(
    day: str, hours: int, position: int
) -> None:
    today = [0.5 + h / 100 for h in range(hours)]
    prices = Prices(api_dict(today), settings=settings())
    with freeze_time(f"{day} 03:30"):
        assert prices.price_now == today[position]
        assert prices.offset_now == Prices.hour_offsets(today)[position]


def test_prices_last_hour_of_a_25_hour_day() -> None:
    today = [0.5 + h / 100 for h in range(25)]
    prices = Prices(api_dict(today), settings=settings())
    with freeze_time(f"{FALL} 23:30"):
        assert prices.price_now == today[24]
        # The dearest hour of the day is still at offset 1.0, so Setpoint 1.0
        # keeps an appliance on all day.
        assert prices.offset_now == 1.0


@pytest.mark.parametrize("hours", [23, 24, 25])
def test_hour_offsets_span_zero_to_one(hours: int) -> None:
    offsets = Prices.hour_offsets([0.5 + h / 100 for h in range(hours)])
    assert min(offsets) == 0.0
    assert max(offsets) == 1.0


@pytest.mark.parametrize("hours", [23, 25])
def test_price_at_offset_one_is_the_dearest(hours: int) -> None:
    today = [0.5 + h / 100 for h in range(hours)]
    prices = Prices(api_dict(today), settings=settings())
    assert prices.get_price_of_the_offset(today, 1.0) == max(today)


@pytest.mark.parametrize(("day", "hours", "position"), DST_DAYS)
def test_ui_current_state_uses_the_position(
    day: str, hours: int, position: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    on_at_position = [h == position for h in range(hours)]
    plan = DayPlan(on_at_position, on_at_position)
    state = AppState()
    state.previous_switch_states = pd.DataFrame()
    monkeypatch.setattr(
        ui_services, "now", lambda: datetime.fromisoformat(f"{day}T03:30")
    )
    current = ui_services._current_state("Tank", plan, [], state)
    assert current is not None
    assert current.price_on is True
