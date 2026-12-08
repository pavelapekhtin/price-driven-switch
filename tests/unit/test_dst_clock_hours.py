"""Price-list positions mapped to local clock hours on DST days (PDS-075).

Europe/Oslo: 2027-03-28 has 23 hours (02:00 is skipped) and 2026-10-25 has 25
(02:00 happens twice). Both are Sundays, so grid rent is the night rate all day,
but the night *window* (scheduling, PDS-051) still follows the clock.
"""

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import pytest
from freezegun import freeze_time

from price_driven_switch.api import ui_services
from price_driven_switch.api.state import AppState
from price_driven_switch.backend.day_hours import clock_hours, hour_starts
from price_driven_switch.backend.grid_rent import (
    add_grid_rent_to_prices,
    is_night_time,
    night_window_hours,
)
from price_driven_switch.backend.prices import Prices
from price_driven_switch.backend.switch_logic import DayPlan

pytestmark = pytest.mark.unit

OSLO = ZoneInfo("Europe/Oslo")
SPRING = date(2027, 3, 28)
FALL = date(2026, 10, 25)
SPRING_CLOCK = [0, 1, *range(3, 24)]
FALL_CLOCK = [0, 1, 2, 2, *range(3, 24)]
GRID = {
    "JanMar": {"Day": 50.0, "Night": 40.0},
    "AprDec": {"Day": 60.0, "Night": 30.0},
}


def test_clock_hours_of_a_normal_day() -> None:
    assert clock_hours(date(2026, 12, 8), OSLO) == list(range(24))


def test_clock_hours_skip_and_repeat_on_dst_days() -> None:
    assert clock_hours(SPRING, OSLO) == SPRING_CLOCK
    assert clock_hours(FALL, OSLO) == FALL_CLOCK


def test_hour_starts_are_local_wall_times() -> None:
    spring = hour_starts(SPRING, OSLO)
    assert len(spring) == 23
    assert spring[2] == datetime(2027, 3, 28, 3)
    fall = hour_starts(FALL, OSLO)
    assert len(fall) == 25
    assert fall[2] == datetime(2026, 10, 25, 2)
    assert fall[3] == datetime(2026, 10, 25, 2, fold=1)
    assert fall[3].fold == 1
    assert fall[24] == datetime(2026, 10, 25, 23)


def test_positions_beyond_the_day_continue_the_count() -> None:
    # A 24-entry list on a 23-hour day: the extra position is clock hour 23 + 1.
    assert clock_hours(SPRING, OSLO, hours=24)[-1] == 0
    assert len(hour_starts(SPRING, OSLO, hours=24)) == 24


@pytest.mark.parametrize(("day", "clock"), [(SPRING, SPRING_CLOCK), (FALL, FALL_CLOCK)])
def test_night_window_follows_the_clock_on_dst_days(
    day: date, clock: list[int]
) -> None:
    night = night_window_hours(day, {}, hours=len(clock))
    assert night == [is_night_time(hour) for hour in clock]
    # 22:00-06:00: the 06:00 hour is day, the hour before it is night.
    six = clock.index(6)
    assert night[six - 1] is True
    assert night[six] is False


@pytest.mark.parametrize(("day", "hours"), [(SPRING, 23), (FALL, 25)])
def test_grid_rent_covers_every_hour_of_a_dst_day(day: date, hours: int) -> None:
    midnight = datetime.combine(day, datetime.min.time())
    result = add_grid_rent_to_prices([1.0] * hours, midnight, GRID)
    night_rate = 1.0 + (GRID["JanMar" if day.month <= 3 else "AprDec"]["Night"] / 100)
    assert result == [pytest.approx(night_rate)] * hours


def settings(**section: Any) -> dict[str, Any]:
    base = {"Timezone": "Europe/Oslo", "IncludeGridRent": True, "GridRent": GRID}
    return {"Appliances": {}, "Settings": base | section}


def api_dict(today: list[float]) -> dict:
    price_info = {"today": [{"total": p} for p in today], "tomorrow": []}
    home = {"currentSubscription": {"priceInfo": price_info}}
    return {"data": {"viewer": {"homes": [home]}}}


@pytest.mark.parametrize(("day", "hours"), [(SPRING, 23), (FALL, 25)])
def test_today_totals_with_grid_rent_on_dst_days(day: date, hours: int) -> None:
    prices = Prices(api_dict([0.5] * hours), settings=settings())
    with freeze_time(f"{day} 10:00"):
        assert len(prices.today_prices) == hours


@pytest.mark.parametrize(("day", "hours"), [(SPRING, 23), (FALL, 25)])
def test_norgespris_has_one_price_per_real_hour(day: date, hours: int) -> None:
    prices = Prices(api_dict([]), settings=settings(UseNorgespris=True))
    with freeze_time(f"{day} 10:00"):
        assert len(prices.energy_prices("today")) == hours


def test_ui_prices_of_a_25_hour_day(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ui_services, "now", lambda: datetime(2026, 10, 25, 10))
    response = ui_services.build_prices(
        api_dict([0.5] * 25), datetime(2026, 10, 25, 9), settings(), "today"
    )
    hours = response.hours
    assert [h.hour for h in hours] == list(range(25))
    assert [h.start.hour for h in hours] == FALL_CLOCK
    assert hours[24].start == datetime(2026, 10, 25, 23)
    assert [h.night for h in hours] == [is_night_time(h) for h in FALL_CLOCK]


def test_ui_next_change_on_a_25_hour_day(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ui_services, "now", lambda: datetime(2026, 10, 25, 3, 30))
    on_last = [h == 24 for h in range(25)]
    state = AppState()
    state.previous_switch_states = pd.DataFrame()
    current = ui_services._current_state("Tank", DayPlan(on_last, on_last), [], state)
    assert current is not None
    assert current.next_change == datetime(2026, 10, 25, 23)


def test_ui_next_change_on_a_23_hour_day(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ui_services, "now", lambda: datetime(2027, 3, 28, 1, 30))
    on_from_three = [h >= 2 for h in range(23)]  # position 2 is 03:00
    state = AppState()
    state.previous_switch_states = pd.DataFrame()
    current = ui_services._current_state(
        "Tank", DayPlan(on_from_three, on_from_three), [], state
    )
    assert current is not None
    assert current.next_change == datetime(2027, 3, 28, 3)
