# mypy: disable-error-code="index,operator"
# pyright: reportGeneralTypeIssues=false, reportArgumentType=false, reportOperatorIssue=false
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import pandas as pd

from price_driven_switch.backend.capacity import effective_limit_kw
from price_driven_switch.backend.day_hours import (
    current_hour_index,
    settings_timezone,
)
from price_driven_switch.backend.grid_rent import night_window_hours
from price_driven_switch.backend.logging_utils import (
    log_if_changed,
    log_switch_decision_summary,
    structured_logger,
)
from price_driven_switch.backend.overrides import DayOverrides, apply_overrides
from price_driven_switch.backend.prices import Prices
from price_driven_switch.backend.scheduler import (
    FixedLoad,
    MovedHour,
    ScheduleWarning,
    StaggerAppliance,
    WindowLimits,
    cheapest_hours_in_windows,
    enforce_window_limits,
    stagger_schedules,
)

DEFAULT_SPREAD = 0.5
DEFAULT_STAGGER_TOLERANCE = 0.05


def load_appliances_df(settings: dict[str, Any]) -> pd.DataFrame:
    """Load appliances from settings.toml into a pandas DataFrame."""
    appliances = settings["Appliances"]
    df = pd.DataFrame.from_dict(appliances, orient="index")  # type: ignore
    df.index.name = "Appliance"
    return df


current_offset: float


def get_price_based_states(
    appliance_df: pd.DataFrame,
    offset_now: float,
) -> pd.DataFrame:
    appliance_df["on"] = appliance_df["Setpoint"] >= offset_now
    structured_logger.log_price_logic_result(appliance_df, offset_now)
    return appliance_df


def is_cheapest_hours(appliance: dict[str, Any]) -> bool:
    return appliance.get("Mode", "price_limit") == "cheapest_hours"


def window_limits(appliance: dict[str, Any]) -> WindowLimits:
    """The appliance's day/night on-hour limits (PDS-051); none when unset."""

    def optional(key: str) -> int | None:
        value = appliance.get(key)
        return None if value is None else int(value)

    return WindowLimits(
        day_min=int(appliance.get("DayMinHours") or 0),
        day_max=optional("DayMaxHours"),
        night_min=int(appliance.get("NightMinHours") or 0),
        night_max=optional("NightMaxHours"),
    )


def needs_day_prices(appliance: dict[str, Any]) -> bool:
    """Whether the appliance's state depends on the whole day's prices."""
    return is_cheapest_hours(appliance) or window_limits(appliance).active


def price_limit_hours(setpoint: float, totals: list[float]) -> list[bool]:
    """Price-rule state per hour: on when Setpoint >= the hour's offset."""
    return [setpoint >= offset for offset in Prices.hour_offsets(totals)]


@dataclass(frozen=True)
class DayPlan:
    """An appliance's on/off per hour of one day, before power limiting.

    `base` is the mode's own rule before the window limits (equal to `hours`
    in cheapest_hours mode, where the limits are part of the solve).
    """

    hours: list[bool]
    base: list[bool]
    warnings: tuple[ScheduleWarning, ...] = ()
    moved: tuple[MovedHour, ...] = ()


def plan_day(
    appliance: dict[str, Any], totals: list[float], night: list[bool]
) -> DayPlan:
    """The day's schedule for a settings.toml appliance; empty without prices.

    The one place the switches and the UI API turn an appliance's mode and
    window limits into hours, so both always agree.
    """
    if not totals:
        return DayPlan([], [])
    limits = window_limits(appliance)
    if is_cheapest_hours(appliance):
        result = cheapest_hours_in_windows(
            totals,
            night,
            int(appliance["HoursPerDay"]),
            float(appliance.get("Spread", DEFAULT_SPREAD)),
            limits,
        )
        return DayPlan(result.hours, result.hours, result.warnings)
    base = price_limit_hours(float(appliance["Setpoint"]), totals)
    result = enforce_window_limits(totals, night, base, limits)
    return DayPlan(result.hours, base, result.warnings)


@dataclass(frozen=True)
class StaggerConfig:
    """Joint-scheduling parameters (PDS-092); see backend/scheduler.py."""

    cap_kw: float | None
    tolerance: float


def stagger_config(
    settings: dict[str, Any], soft_cap_kw: float | None = None
) -> StaggerConfig | None:
    """None unless the global Stagger setting is on (the default is off).

    The target cap is MaxPower minus BaselineKw (untracked load); with power
    limiting off (MaxPower 0) there is no cap and any overlap is avoided
    within the tolerance. A capacity soft cap (PDS-050) replaces MaxPower
    when it is lower (or when limiting is off).
    """
    section = settings.get("Settings", {}) or {}
    if not section.get("Stagger", False):
        return None
    max_power = effective_limit_kw(float(section.get("MaxPower", 0.0)), soft_cap_kw)
    baseline = float(section.get("BaselineKw", 0.0))
    return StaggerConfig(
        cap_kw=max_power - baseline if max_power > 0 else None,
        tolerance=float(section.get("StaggerTolerance", DEFAULT_STAGGER_TOLERANCE)),
    )


def plan_appliances(
    settings: dict[str, Any],
    totals: list[float],
    night: list[bool],
    forced: dict[str, DayOverrides] | None = None,
    soft_cap_kw: float | None = None,
) -> dict[str, DayPlan]:
    """The day's plan for every settings.toml appliance, before overrides.

    The one function the switches, `/api/ui/schedule` and the preview call.
    With Stagger off it is `plan_day` per appliance. With Stagger on the
    cheapest_hours appliances are scheduled jointly (PDS-092): the
    price_limit appliances' hours and all forced-on manual overrides are
    counted as fixed load, and `DayPlan.moved` says which hours moved away
    from which appliances.
    """
    appliances = settings.get("Appliances", {})
    plans = {name: plan_day(a, totals, night) for name, a in appliances.items()}
    config = stagger_config(settings, soft_cap_kw)
    cheapest = [name for name, a in appliances.items() if is_cheapest_hours(a)]
    if config is None or not totals or not cheapest:
        return plans
    forced = forced or {}
    fixed = [
        FixedLoad(
            name=name,
            power_kw=float(a["Power"]),
            hours=tuple(apply_overrides(plans[name].hours, forced.get(name, {}))),
        )
        for name, a in appliances.items()
        if not is_cheapest_hours(a)
    ]
    joint = stagger_schedules(
        totals,
        night,
        [
            StaggerAppliance(
                name=name,
                power_kw=float(appliances[name]["Power"]),
                priority=int(appliances[name]["Priority"]),
                hours_per_day=int(appliances[name]["HoursPerDay"]),
                spread=float(appliances[name].get("Spread", DEFAULT_SPREAD)),
                limits=window_limits(appliances[name]),
                forced=tuple(
                    (hour, state == "on")
                    for hour, state in sorted(forced.get(name, {}).items())
                ),
            )
            for name in cheapest
        ],
        cap_kw=config.cap_kw,
        tolerance=config.tolerance,
        fixed=fixed,
    )
    for name in cheapest:
        result = joint[name]
        plans[name] = DayPlan(result.hours, result.hours, result.warnings, result.moved)
    return plans


def moved_text(moved: tuple[MovedHour, ...]) -> str:
    """'moved 00, 01 to avoid overlap with Tank' (empty when nothing moved)."""
    names = sorted({name for item in moved for name in item.avoided})
    if not moved:
        return ""
    hours = ", ".join(f"{item.hour:02d}" for item in moved)
    avoided = f" to avoid overlap with {', '.join(names)}" if names else ""
    return f"moved {hours}{avoided}"


def _limits_text(limits: WindowLimits) -> str:
    def span(low: int, high: int | None) -> str:
        return f"{low}-{'*' if high is None else high}"

    return (
        f"day {span(limits.day_min, limits.day_max)} h, "
        f"night {span(limits.night_min, limits.night_max)} h"
    )


def set_price_only_based_states(
    settings: dict[str, Any],
    offset_now: float,
    today_prices: list[float] | None = None,
    hour_now: int | None = None,
    today: date | None = None,
    overrides: dict[str, DayOverrides] | None = None,
    soft_cap_kw: float | None = None,
) -> pd.DataFrame:
    """On/off per appliance before power limiting.

    `price_limit` appliances (the default) are on when Setpoint >= offset_now.
    `cheapest_hours` appliances follow the scheduler over today's total prices
    at `hour_now` (default: the current hour's position in today's price list,
    which differs from the clock hour after a DST change); without prices they
    stay off.
    Day/night window limits (either mode) are applied over today's prices, the
    windows taken from the grid-rent tariff for `today` (default: the current
    date); a price_limit appliance without prices keeps the setpoint rule.
    Manual `overrides` for today (appliance -> price-list position -> on/off,
    PDS-052) then replace the automatic value of the current hour; power
    limiting runs after this and may still hold a forced-on appliance off.
    `soft_cap_kw` (capacity soft cap, PDS-050) only tightens the stagger target.
    """
    output = get_price_based_states(load_appliances_df(settings), offset_now)
    appliances = settings["Appliances"]
    scheduled = [name for name, a in appliances.items() if needs_day_prices(a)]
    forced = {name: f for name, f in (overrides or {}).items() if name in appliances}
    if not scheduled and not any(forced.values()):
        return output
    tz = settings_timezone(settings)
    hour = current_hour_index(tz) if hour_now is None else hour_now
    _apply_day_schedules(
        output, settings, scheduled, today_prices, hour, today, forced, soft_cap_kw
    )
    for name, day_forced in forced.items():
        if hour in day_forced:
            on = day_forced[hour] == "on"
            output.at[name, "on"] = on
            structured_logger.logger.log_manual_override(name, hour, on)
    output["on"] = [bool(state) for state in output["on"].tolist()]
    return output


def _apply_day_schedules(
    output: pd.DataFrame,
    settings: dict[str, Any],
    scheduled: list[str],
    today_prices: list[float] | None,
    hour: int,
    today: date | None,
    forced: dict[str, DayOverrides] | None = None,
    soft_cap_kw: float | None = None,
) -> None:
    """Set the current hour's state of appliances that need the day's prices."""
    if not scheduled:
        return
    appliances = settings["Appliances"]
    prices = today_prices or []
    tz = settings_timezone(settings)
    the_date = datetime.now().date() if today is None else today
    grid_config = settings.get("Settings", {}).get("GridRent", {}) or {}
    night = night_window_hours(the_date, grid_config, hours=len(prices), tz=tz)
    states = output["on"].tolist()
    plans = plan_appliances(settings, prices, night, forced, soft_cap_kw=soft_cap_kw)
    staggered = stagger_config(settings) is not None
    for name in scheduled:
        appliance = appliances[name]
        if not prices and not is_cheapest_hours(appliance):
            continue
        plan = plans[name]
        hours = plan.hours
        on = bool(hours[min(hour, len(hours) - 1)]) if hours else False
        states[output.index.get_loc(name)] = on
        chosen = [h for h, h_on in enumerate(hours) if h_on]
        limits = window_limits(appliance)
        if staggered and is_cheapest_hours(appliance) and hours:
            structured_logger.logger.log_stagger_schedule(
                name, chosen, on, moved_text(plan.moved), plan.warnings
            )
        elif limits.active:
            mode = appliance.get("Mode", "price_limit")
            structured_logger.logger.log_window_schedule(
                name, mode, _limits_text(limits), chosen, on, plan.warnings
            )
        else:
            structured_logger.logger.log_cheapest_hours_schedule(
                name,
                int(appliance["HoursPerDay"]),
                float(appliance.get("Spread", DEFAULT_SPREAD)),
                chosen,
                on,
            )
    output["on"] = [bool(state) for state in states]


def check_frames(df1: pd.DataFrame, df2: pd.DataFrame, ignore_column: str) -> bool:
    # Selecting all columns except the one to ignore
    df1_filtered = df1[df1.columns.difference([ignore_column])]  # type: ignore
    df2_filtered = df2[df2.columns.difference([ignore_column])]  # type: ignore

    # Comparing the filtered DataFrames
    return df1_filtered.equals(df2_filtered)


def limit_power(
    switch_states: pd.DataFrame,
    power_limit: float,
    power_now: int,
    prev_states: pd.DataFrame,
) -> pd.DataFrame:
    switch_df = switch_states
    prev_states_df = prev_states

    # fallback case
    if power_limit == 0 or power_now == 0:
        log_if_changed("[POWER] Power limiting bypassed (zero power or limit)", 60)
        return switch_df

    elif switch_df.equals(prev_states_df) or not check_frames(
        switch_df, prev_states_df, "on"
    ):
        if power_now < power_limit * 1000:
            structured_logger.logger.log_power_limiting_decision(
                power_now, power_limit, "OK"
            )
            return switch_df
        if power_now > power_limit * 1000:
            total_power = power_now
            excess_w = power_now - power_limit * 1000
            structured_logger.logger.log_power_limiting_decision(
                power_now, power_limit, "OVER", f"Reducing power by {excess_w}W"
            )

            for priority in range(0, switch_df["Priority"].max() + 1):
                for index, prev_row in switch_df.iterrows():
                    if prev_row["Priority"] == priority and prev_row["on"] is True:
                        total_power = total_power - prev_row["Power"] * 1000
                        switch_df.at[index, "on"] = False
                        structured_logger.log_appliance_turned_off(
                            str(index),
                            float(prev_row["Power"]),
                            int(prev_row["Priority"]),
                        )
                        if total_power < power_limit * 1000:
                            break
                if total_power < power_limit * 1000:
                    break
            return switch_df

    # case of valid pervious state persent
    elif check_frames(switch_df, prev_states_df, "on") and not switch_df.equals(
        prev_states_df
    ):
        if power_now < power_limit * 1000:
            power_reserve = power_limit * 1000 - power_now
            structured_logger.logger.log_power_limiting_decision(
                power_now,
                power_limit,
                "RESERVE",
                f"Checking if appliances can be turned ON with {power_reserve}W available",
            )
            for priority in range(0, prev_states_df["Priority"].max() + 1):
                for index, prev_row in prev_states_df.iterrows():
                    # check if appliance was on in swtich_df but is off in prev_states_df
                    if (
                        (prev_row["Priority"] == priority)
                        and (prev_row["on"] == False)  # noqa: E712
                        and (switch_df.at[index, "on"] == True)  # noqa: E712
                    ):
                        total_power = power_now + prev_row["Power"] * 1000
                        if prev_row["Power"] < power_reserve / 1000:
                            prev_states_df.at[index, "on"] = True
                            power_reserve = power_reserve - prev_row["Power"] * 1000
                            structured_logger.log_appliance_turned_on(
                                str(index),
                                float(prev_row["Power"]),
                                int(prev_row["Priority"]),
                            )
                    if switch_df.at[index, "on"] == False:  # noqa: E712
                        prev_states_df.at[index, "on"] = False

            # Log final summary for this case
            log_switch_decision_summary(
                switch_df,
                prev_states_df,
                power_now,
                power_limit,
                0.5,  # Default price offset for logging
            )
            return prev_states_df

        else:
            total_power = power_now
            excess_w = total_power - power_limit * 1000
            structured_logger.logger.log_power_limiting_decision(
                power_now,
                power_limit,
                "OVER",
                f"Reducing power by {excess_w}W from existing state",
            )

            for priority in range(0, switch_df["Priority"].max() + 1):
                for index, prev_row in prev_states_df.iterrows():
                    if prev_row["Priority"] == priority and prev_row["on"] is True:
                        total_power = total_power - prev_row["Power"] * 1000
                        prev_states_df.at[index, "on"] = False
                        structured_logger.log_appliance_turned_off(
                            str(index),
                            float(prev_row["Power"]),
                            int(prev_row["Priority"]),
                        )
                        if total_power < power_limit * 1000:
                            break
                if total_power < power_limit * 1000:
                    break
            return prev_states_df

    structured_logger.log_error_state("Unexpected code path in limit_power function")
    return switch_df
