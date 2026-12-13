from collections.abc import Hashable
from datetime import UTC, datetime
from typing import Any, Protocol

import pandas as pd
from fastapi import HTTPException

from price_driven_switch.api import capacity_services
from price_driven_switch.api.state import AppState, LimitingEvent
from price_driven_switch.backend.capacity import effective_limit_kw
from price_driven_switch.backend.day_hours import settings_timezone
from price_driven_switch.backend.logging_utils import (
    log_if_changed,
    log_switch_decision_summary,
    structured_logger,
)
from price_driven_switch.backend.overrides import OverrideStore
from price_driven_switch.backend.price_file import PriceFile
from price_driven_switch.backend.prices import Prices
from price_driven_switch.backend.switch_logic import (
    limit_power,
    needs_day_prices,
    set_price_only_based_states,
)


class PowerReader(Protocol):
    power_reading: int


async def price_only_switch_states(
    settings: dict[str, Any], state: AppState
) -> pd.DataFrame:
    """Each appliance's state from its mode alone, before power limiting.

    Today's total prices are loaded only when an appliance needs
    them (cheapest_hours, or day/night limits); otherwise the current offset.
    Today's manual hour overrides (config/overrides.json) replace the mode's
    value; power limiting runs after this. With Stagger and the capacity
    soft cap on (PDS-050) the joint schedule targets the soft cap.
    """
    price_dict = await PriceFile().load_prices()
    current_offset = Prices(price_dict).offset_now
    today_prices = None
    if any(needs_day_prices(a) for a in settings["Appliances"].values()):
        today_prices = Prices(price_dict, settings=settings).today_prices
    result = set_price_only_based_states(
        settings=settings,
        offset_now=current_offset,
        today_prices=today_prices,
        overrides=OverrideStore().day_all(datetime.now().date()),
        soft_cap_kw=_stagger_soft_cap(settings),
    )
    # Store offset for logging context
    state.last_price_offset = current_offset
    return result


def _stagger_soft_cap(settings: dict[str, Any]) -> float | None:
    if not (settings.get("Settings") or {}).get("Stagger", False):
        return None
    return capacity_services.current_stagger_soft_cap(settings)


def power_limit(settings: dict[str, Any]) -> float:
    return settings["Settings"]["MaxPower"]


def capacity_limited(
    settings: dict[str, Any], state: AppState, power_reading: int
) -> float:
    """MaxPower, or min(MaxPower, capacity budget) with protection on (PDS-050).

    The budget is max(step bound - margin, free level); see
    `capacity_services`. Off by default; when off this is exactly MaxPower.
    """
    cap = capacity_services.current_soft_cap(settings, state.history, power_reading)
    if cap is None:
        return power_limit(settings)
    limit = effective_limit_kw(power_limit(settings), cap)
    log_if_changed(f"[CAPACITY] Protecting the capacity step: limit {limit} kW", 60)
    return limit


def limit_and_record(
    price_states: pd.DataFrame,
    settings: dict[str, Any],
    state: AppState,
    tibber: PowerReader | None,
    *,
    log_start: bool,
) -> pd.DataFrame:
    """Apply the power limit to price-only states and remember the result.

    Shared by `/api/` (`log_start=True`) and `/appliance/{name}`. The result is
    stored as the previous states before the caller looks anything up, so an
    unknown appliance (404) still updates them.

    Concurrent requests are serialised on `state.switch_states_lock`, and
    `limit_power` gets a copy of the previous states (it mutates its input), so
    a frame already returned to an earlier request is never rewritten.
    """
    power_reading = tibber.power_reading if tibber else 0
    current_power_limit = capacity_limited(settings, state, power_reading)
    current_offset = state.last_price_offset

    # limit_power may switch rows of price_states off in place; note first
    # which appliances the price rule wanted on.
    price_on = [str(name) for name, row in price_states.iterrows() if bool(row["on"])]

    with state.switch_states_lock:
        if log_start:
            # Log start of decision process
            structured_logger.log_power_limit_start(
                power_reading, current_power_limit, state.previous_switch_states
            )

        limited_states = limit_power(
            switch_states=price_states,
            power_limit=current_power_limit,
            prev_states=state.previous_switch_states.copy(),
            power_now=power_reading,
        )

        # Log comprehensive summary of the decision
        log_switch_decision_summary(
            price_states,
            limited_states,
            power_reading,
            current_power_limit,
            current_offset,
        )

        state.previous_switch_states = limited_states
        record_decision(
            state,
            price_on,
            limited_states,
            power_reading,
            settings,
            budget_kw=current_power_limit,
        )
        return limited_states


def record_decision(
    state: AppState,
    price_on: list[str],
    limited_states: pd.DataFrame,
    power_reading: int,
    settings: dict[str, Any],
    budget_kw: float | None = None,
) -> None:
    """Remember when the last decision ran and what power limiting held off.

    `budget_kw` is the limit used (default MaxPower; lower while the capacity
    soft cap applies).
    """
    now = datetime.now()
    state.last_decision_at = now
    held_off = [
        name
        for name in price_on
        if name in limited_states.index and not bool(limited_states.at[name, "on"])
    ]
    if held_off:
        state.last_limiting_event = LimitingEvent(
            at=now,
            power_w=int(power_reading),
            budget_kw=float(power_limit(settings) if budget_kw is None else budget_kw),
            held_off=held_off,
        )
    # Consumption history: what the app decided this hour (PDS-039).
    state.history.observe_decision(
        datetime.now(UTC), settings_timezone(settings), limited_states
    )


def create_on_status_dict(switches_df: pd.DataFrame) -> dict[Hashable | None, int]:
    on_status_dict = {}
    for appliance, row in switches_df.iterrows():
        on_status_dict[appliance] = 1 if bool(row["on"]) else 0
    return on_status_dict


def appliance_names(settings: dict[str, Any]) -> list[str]:
    """Get list of all appliance names from settings."""
    return list(settings["Appliances"].keys())


def appliance_name_to_url_safe(name: str) -> str:
    """Convert appliance name to URL-safe format by replacing spaces with underscores."""
    return name.replace(" ", "_")


def url_safe_to_appliance_name(url_name: str) -> str:
    """Convert URL-safe name back to appliance name by replacing underscores with spaces."""
    return url_name.replace("_", " ")


def get_individual_appliance_state(
    appliance_name: str, switches_df: pd.DataFrame
) -> int:
    """Get on/off state for a specific appliance."""
    if appliance_name not in switches_df.index:
        raise HTTPException(
            status_code=404, detail=f"Appliance '{appliance_name}' not found"
        )

    row = switches_df.loc[appliance_name]
    return 1 if bool(row["on"]) else 0
