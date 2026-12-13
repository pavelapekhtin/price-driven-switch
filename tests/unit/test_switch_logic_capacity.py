"""The capacity soft cap in the switch logic (PDS-050).

`soft_cap_kw` (None = no capacity protection, today's behaviour) tightens the
stagger target cap and, through `effective_limit_kw`, the `limit_power` budget.
"""

from datetime import date
from typing import Any
from unittest.mock import patch

import pandas as pd
import pytest

from price_driven_switch.api.state import empty_switch_states
from price_driven_switch.backend.capacity import effective_limit_kw
from price_driven_switch.backend.switch_logic import (
    StaggerConfig,
    limit_power,
    plan_appliances,
    set_price_only_based_states,
    stagger_config,
)

pytestmark = pytest.mark.unit

RISING = [0.5 + h / 100 for h in range(24)]
NIGHT = [h < 6 or h >= 22 for h in range(24)]


def settings(**section: Any) -> dict[str, Any]:
    return {
        "Appliances": {
            "Tank": {
                "Setpoint": 1.0,
                "Power": 2.0,
                "Priority": 2,
                "Mode": "cheapest_hours",
                "HoursPerDay": 6,
                "Spread": 0.0,
            },
            "Floor": {
                "Setpoint": 1.0,
                "Power": 2.0,
                "Priority": 1,
                "Mode": "cheapest_hours",
                "HoursPerDay": 6,
                "Spread": 0.0,
            },
        },
        "Settings": {"MaxPower": 10.0, "Timezone": "Europe/Oslo"} | section,
    }


def test_soft_cap_tightens_the_stagger_target() -> None:
    on = settings(Stagger=True, BaselineKw=1.0)
    assert stagger_config(on).cap_kw == 9.0  # type: ignore[union-attr]
    assert stagger_config(on, soft_cap_kw=4.0) == StaggerConfig(
        cap_kw=3.0, tolerance=0.05
    )
    # A soft cap above MaxPower changes nothing.
    assert stagger_config(on, soft_cap_kw=12.0).cap_kw == 9.0  # type: ignore[union-attr]
    # Power limiting off: the soft cap alone is the target.
    off = settings(Stagger=True, MaxPower=0.0, BaselineKw=1.0)
    assert stagger_config(off, soft_cap_kw=4.0).cap_kw == 3.0  # type: ignore[union-attr]
    # Stagger off: no joint schedule, whatever the soft cap.
    assert stagger_config(settings(), soft_cap_kw=4.0) is None


def test_soft_cap_moves_staggered_hours_apart() -> None:
    on = settings(Stagger=True, StaggerTolerance=1.0)
    together = plan_appliances(on, RISING, NIGHT)
    apart = plan_appliances(on, RISING, NIGHT, soft_cap_kw=3.0)
    overlap = sum(
        a and b
        for a, b in zip(together["Tank"].hours, together["Floor"].hours, strict=True)
    )
    assert overlap == 6  # 2 + 2 kW fits under MaxPower 10
    assert not any(
        a and b for a, b in zip(apart["Tank"].hours, apart["Floor"].hours, strict=True)
    )


def test_no_soft_cap_reproduces_todays_plans() -> None:
    on = settings(Stagger=True)
    assert plan_appliances(on, RISING, NIGHT, soft_cap_kw=None) == plan_appliances(
        on, RISING, NIGHT
    )


def test_set_price_only_based_states_passes_the_soft_cap_on() -> None:
    on = settings(Stagger=True, StaggerTolerance=1.0)
    with patch(
        "price_driven_switch.backend.switch_logic.plan_appliances",
        wraps=plan_appliances,
    ) as spy:
        set_price_only_based_states(
            on,
            offset_now=0.5,
            today_prices=RISING,
            hour_now=0,
            today=date(2026, 12, 7),
            soft_cap_kw=3.0,
        )
    assert spy.call_args.kwargs["soft_cap_kw"] == 3.0


@pytest.mark.parametrize(
    ("max_power", "cap", "expected"),
    [
        (10.0, None, 10.0),  # no protection: MaxPower as today
        (0.0, None, 0.0),  # limiting off stays off
        (10.0, 9.0, 9.0),
        (8.0, 9.0, 8.0),
        (0.0, 9.0, 9.0),  # limiting off: the soft cap alone
        # A zero budget (margin >= step bound, free level 0) is "no capacity
        # cap", never "no limit": MaxPower stays in force (PDS-101).
        (10.0, 0.0, 10.0),
        (0.0, 0.0, 0.0),
    ],
)
def test_effective_limit(max_power: float, cap: float | None, expected: float) -> None:
    assert effective_limit_kw(max_power, cap) == expected


def frame(on: list[bool]) -> pd.DataFrame:
    return pd.DataFrame(
        {"Power": [2.0, 2.0], "Priority": [1, 2], "on": on},
        index=pd.Index(["Floor", "Tank"], name="Appliance"),
    )


def test_limit_power_trims_to_the_soft_cap() -> None:
    # 9.5 kW now: under MaxPower 10, over a 9 kW soft cap.
    states = frame([True, True])
    kept = limit_power(
        states.copy(), effective_limit_kw(10.0, None), 9500, empty_switch_states()
    )
    assert kept["on"].tolist() == [True, True]
    trimmed = limit_power(
        states.copy(), effective_limit_kw(10.0, 9.0), 9500, empty_switch_states()
    )
    assert trimmed["on"].tolist() == [False, True]


def test_zero_capacity_budget_keeps_maxpower_limiting() -> None:
    # 10.5 kW now, over MaxPower 10; a 0 kW capacity budget must not turn
    # limiting off (limit_power reads a 0 limit as "bypass").
    states = frame([True, True])
    trimmed = limit_power(
        states.copy(), effective_limit_kw(10.0, 0.0), 10500, empty_switch_states()
    )
    assert trimmed["on"].tolist() == [False, True]
    # The stagger target keeps MaxPower too.
    on = settings(Stagger=True, BaselineKw=1.0)
    assert stagger_config(on, soft_cap_kw=0.0).cap_kw == 9.0  # type: ignore[union-attr]
