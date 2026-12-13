"""Computations behind the /api/ui/ endpoints.

Everything here reuses the switch logic's own building blocks (`Prices`, the
grid-rent tariff, `PriceFile`, the configuration module), so the schedule the UI
shows is the one the switches follow. Times are naive local time, like the rest
of the service; `now()` is the single clock so tests can pin it.
"""

import os
import threading
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from loguru import logger

from price_driven_switch.api import capacity_services
from price_driven_switch.api import ui_schemas as s
from price_driven_switch.api.state import AppState
from price_driven_switch.backend.app_version import app_version
from price_driven_switch.backend.capacity import (
    CapacityConfig,
    capacity_config,
    period_for,
)
from price_driven_switch.backend.configuration import (
    PATH_SETTINGS,
    load_settings_file,
    save_api_key,
    save_settings_now,
)
from price_driven_switch.backend.day_hours import (
    DEFAULT_TIMEZONE,
    hour_index,
    hour_starts,
    hours_in_day,
    settings_timezone,
)
from price_driven_switch.backend.grid_rent import (
    DEFAULT_NIGHT_END,
    DEFAULT_NIGHT_START,
    add_grid_rent_to_prices,
    get_active_tariff,
    get_grid_rent_rate,
    is_night_time,
    is_weekend_or_holiday,
    night_window_hours,
)
from price_driven_switch.backend.history_recorder import DEFAULT_RETENTION_MONTHS
from price_driven_switch.backend.overrides import (
    DayOverrides,
    OverrideStore,
    apply_overrides,
    forced_list,
)
from price_driven_switch.backend.price_file import TOMORROW_REFRESH_TIME, PriceFile
from price_driven_switch.backend.prices import Prices
from price_driven_switch.backend.scheduler import MovedHour, schedule_summary
from price_driven_switch.backend.switch_logic import (
    DEFAULT_STAGGER_TOLERANCE,
    DayPlan,
    plan_appliances,
)
from price_driven_switch.backend.tibber_connection import (
    TibberConnection,
    TibberRealtimeConnection,
)


def now() -> datetime:
    return datetime.now()


def day_date(day: s.Day) -> date:
    today = now().date()
    return today if day == "today" else today + timedelta(days=1)


# Price cache -----------------------------------------------------------------


async def load_price_snapshot() -> tuple[datetime | None, dict]:
    """Refresh the price cache like /api/ does, falling back to what is cached.

    When Tibber cannot be reached the last cached prices are returned, so the UI
    can show them marked stale instead of failing.
    """
    price_file = PriceFile()
    try:
        await price_file.load_prices()
    except Exception as error:
        logger.warning(f"[UI] Price refresh failed, using cached prices: {error}")
    return price_file.cached()


def cache_is_current(fetched_at: datetime | None) -> bool:
    return fetched_at is not None and fetched_at.date() == now().date()


# Prices ----------------------------------------------------------------------


def _settings_section(settings: dict[str, Any]) -> dict[str, Any]:
    return settings.get("Settings", {})


def price_source(settings: dict[str, Any]) -> s.PriceSource:
    return "norgespris" if _settings_section(settings).get("UseNorgespris") else "spot"


def day_totals(api_dict: dict, settings: dict[str, Any], day: s.Day) -> list[float]:
    """Total prices in NOK/kWh exactly as the switch logic computes them."""
    prices = Prices(api_dict, settings=settings)
    energy = prices.energy_prices(day)
    section = _settings_section(settings)
    if not energy or not section.get("IncludeGridRent", True):
        return energy
    midnight = datetime.combine(day_date(day), time())
    return add_grid_rent_to_prices(
        energy, midnight, section.get("GridRent", {}), settings_timezone(settings)
    )


def build_prices(
    api_dict: dict, fetched_at: datetime | None, settings: dict[str, Any], day: s.Day
) -> s.PricesResponse:
    section = _settings_section(settings)
    grid_config = section.get("GridRent", {})
    include = bool(section.get("IncludeGridRent", True))
    the_date = day_date(day)
    prices = Prices(api_dict, settings=settings)
    energy = prices.energy_prices(day)
    totals = day_totals(api_dict, settings, day)

    # `hour` is the position in the day's list; `start` is its local clock time
    # (they differ after a DST change, PDS-075).
    starts = hour_starts(the_date, settings_timezone(settings), len(energy))
    hours = []
    for (hour, energy_nok), start in zip(enumerate(energy), starts, strict=True):
        tariff = get_active_tariff(start, grid_config)
        night = is_night_time(start.hour, tariff["NightStart"], tariff["NightEnd"])
        hours.append(
            s.HourPrice(
                hour=hour,
                start=start,
                energy=round(energy_nok * 100, 4),
                grid_rent=round(float(get_grid_rent_rate(start, grid_config)), 4),
                total=round(totals[hour] * 100, 4),
                night=night,
                grid_rate="night" if night or is_weekend_or_holiday(start) else "day",
            )
        )

    tariff = get_active_tariff(datetime.combine(the_date, time()), grid_config)
    return s.PricesResponse(
        day=day,
        date=the_date,
        published=bool(hours),
        tomorrow_published=bool(prices.spot_prices("tomorrow")),
        stale=not cache_is_current(fetched_at),
        fetched_at=fetched_at,
        price_source=price_source(settings),
        norgespris_rate=float(section.get("NorgesprisRate", 50.0)),
        include_grid_rent=include,
        night_window=s.NightWindow(
            start=tariff.get("NightStart", DEFAULT_NIGHT_START),
            end=tariff.get("NightEnd", DEFAULT_NIGHT_END),
        ),
        hours=hours,
    )


# Schedule --------------------------------------------------------------------


def day_night(settings: dict[str, Any], day: s.Day, hours: int) -> list[bool]:
    """Per hour of the day: in the tariff's night window (the scheduling window)."""
    grid_config = _settings_section(settings).get("GridRent", {}) or {}
    return night_window_hours(
        day_date(day), grid_config, hours=hours, tz=settings_timezone(settings)
    )


def moved_out(moved: tuple[MovedHour, ...]) -> list[s.MovedHour]:
    return [s.MovedHour(hour=m.hour, avoided=list(m.avoided)) for m in moved]


def mode_fields(appliance: dict[str, Any]) -> s.ModeFields:
    """The mode part of a settings.toml appliance (no Mode means price_limit)."""

    def optional(key: str) -> int | None:
        value = appliance.get(key)
        return int(value) if value is not None else None

    return s.ModeFields(
        mode=appliance.get("Mode", "price_limit"),
        setpoint=float(appliance["Setpoint"]),
        hours_per_day=optional("HoursPerDay"),
        spread=float(appliance.get("Spread", 0.5)),
        day_min_hours=int(appliance.get("DayMinHours") or 0),
        day_max_hours=optional("DayMaxHours"),
        night_min_hours=int(appliance.get("NightMinHours") or 0),
        night_max_hours=optional("NightMaxHours"),
    )


# settings.toml keys that are written only when set; dropped when cleared.
_OPTIONAL_KEYS = (
    "HoursPerDay",
    "DayMinHours",
    "DayMaxHours",
    "NightMinHours",
    "NightMaxHours",
)


def _mode_toml(fields: s.ModeFields) -> dict[str, Any]:
    """settings.toml keys for the mode part; unset optional keys are left out."""
    data: dict[str, Any] = {
        "Setpoint": fields.setpoint,
        "Mode": fields.mode,
        "Spread": fields.spread,
    }
    optional = {
        "HoursPerDay": fields.hours_per_day,
        "DayMinHours": fields.day_min_hours or None,
        "DayMaxHours": fields.day_max_hours,
        "NightMinHours": fields.night_min_hours or None,
        "NightMaxHours": fields.night_max_hours,
    }
    data.update({key: value for key, value in optional.items() if value is not None})
    return data


def _next_change(
    current: bool,
    today_rest: list[bool],
    tomorrow: list[bool],
    hour_now: int,
    tz: ZoneInfo,
) -> datetime | None:
    """Local start time of the next hour whose state differs from `current`.

    Positions map to clock times through the day's real hours (PDS-075)."""
    today = now().date()
    starts = hour_starts(today, tz, hour_now + 1 + len(today_rest))
    for offset, on in enumerate(today_rest, start=hour_now + 1):
        if on != current:
            return starts[offset]
    tomorrow_starts = hour_starts(today + timedelta(days=1), tz, len(tomorrow))
    for start, on in zip(tomorrow_starts, tomorrow, strict=True):
        if on != current:
            return start
    return None


def _current_state(
    name: str,
    plan: DayPlan,
    tomorrow_hours: list[bool],
    state: AppState,
    mode: s.ApplianceMode = "price_limit",
    tz: ZoneInfo | None = None,
    forced: DayOverrides | None = None,
) -> s.CurrentState | None:
    """The appliance's state now; `plan.hours` already has `forced` applied."""
    forced = forced or {}
    hours = plan.hours
    tz = tz or ZoneInfo(DEFAULT_TIMEZONE)
    # Position in today's hour list, not the clock hour (they differ on DST days).
    hour_now = hour_index(now(), tz)
    if hour_now >= len(hours):
        return None
    price_on = hours[hour_now]
    rule_on = plan.base[hour_now]
    previous = state.previous_switch_states
    on = price_on
    if name in previous.index:
        on = price_on and bool(previous.at[name, "on"])
    cheapest = mode == "cheapest_hours"
    if price_on and not on:
        reason: s.StateReason = "held_off"
    elif hour_now in forced:
        reason = "forced_on" if price_on else "forced_off"
    elif price_on != rule_on:
        reason = "window_minimum" if price_on else "window_maximum"
    elif price_on:
        reason = "cheapest_hours" if cheapest else "within_limit"
    else:
        reason = "not_cheapest_hours" if cheapest else "above_limit"
    return s.CurrentState(
        on=on,
        price_on=price_on,
        reason=reason,
        next_change=_next_change(
            price_on, hours[hour_now + 1 :], tomorrow_hours, hour_now, tz
        ),
    )


def mode_cutoff(
    fields: s.ModeFields, totals: list[float], prices: Prices
) -> float | None:
    """Price at the setpoint for the day in øre/kWh; None in cheapest_hours
    mode or without prices."""
    if not totals or fields.mode != "price_limit":
        return None
    threshold = prices.get_price_of_the_offset(totals, fields.setpoint)
    return round(threshold * 100, 4)


def build_schedule(
    api_dict: dict, settings: dict[str, Any], day: s.Day, state: AppState
) -> s.ScheduleResponse:
    totals = day_totals(api_dict, settings, day)
    tomorrow_totals = (
        day_totals(api_dict, settings, "tomorrow") if day == "today" else []
    )
    night = day_night(settings, day, len(totals))
    tomorrow_night = day_night(settings, "tomorrow", len(tomorrow_totals))
    prices = Prices(api_dict, settings=settings)
    tz = settings_timezone(settings)
    store = OverrideStore()
    the_date = day_date(day)
    forced_day = store.day_all(the_date, today=now().date())
    forced_tomorrow = store.day_all(the_date + timedelta(days=1), today=now().date())
    # The switches' own planner, so a staggered schedule (PDS-092) matches too.
    # With Stagger and the capacity soft cap on (PDS-050), the same target cap;
    # tomorrow's plan gets tomorrow's cap, without today's free level (PDS-102).
    tomorrow_cap = capacity_services.current_tomorrow_stagger_soft_cap(settings)
    soft_cap = (
        capacity_services.current_stagger_soft_cap(settings)
        if day == "today"
        else tomorrow_cap
    )
    plans = plan_appliances(settings, totals, night, forced_day, soft_cap_kw=soft_cap)
    tomorrow_plans = plan_appliances(
        settings,
        tomorrow_totals,
        tomorrow_night,
        forced_tomorrow,
        soft_cap_kw=tomorrow_cap,
    )
    appliances = []
    for name, appliance in settings.get("Appliances", {}).items():
        fields = mode_fields(appliance)
        forced = forced_day.get(name, {})
        auto = plans[name]
        # Overrides replace the mode's value; the mode's own plan is unchanged.
        plan = DayPlan(apply_overrides(auto.hours, forced), auto.base, auto.warnings)
        hours = plan.hours
        cutoff = mode_cutoff(fields, totals, prices)
        current = None
        if day == "today" and hours:
            tomorrow_hours = apply_overrides(
                tomorrow_plans[name].hours, forced_tomorrow.get(name, {})
            )
            current = _current_state(
                name, plan, tomorrow_hours, state, fields.mode, tz, forced
            )
        appliances.append(
            s.ApplianceSchedule(
                **fields.model_dump(),
                name=name,
                cutoff=cutoff,
                hours=hours,
                forced=forced_list(forced, len(hours)),
                warnings=list(plan.warnings),
                moved=moved_out(auto.moved),
                current=current,
            )
        )
    return s.ScheduleResponse(
        day=day, date=day_date(day), published=bool(totals), appliances=appliances
    )


def build_preview(
    api_dict: dict, settings: dict[str, Any], request: s.PreviewRequest
) -> s.PreviewResponse:
    """The day's schedule for draft appliance settings, from the same planner
    the switches use (`plan_appliances`), with the draft manual overrides
    applied over it (they count in the summary as shown). The draft takes the
    place of the stored appliance `request.name` among the stored ones, so
    with Stagger on its hours are its share of the joint schedule. Reads only;
    nothing is saved."""
    totals = day_totals(api_dict, settings, request.day)
    forced: DayOverrides = {o.hour: o.state for o in request.overrides}
    name, draft_settings = _with_draft(settings, request)
    stored_forced = OverrideStore().day_all(day_date(request.day), today=now().date())
    plan = plan_appliances(
        draft_settings,
        totals,
        day_night(settings, request.day, len(totals)),
        {**stored_forced, name: forced},
        soft_cap_kw=(
            capacity_services.current_stagger_soft_cap(settings)
            if request.day == "today"
            else capacity_services.current_tomorrow_stagger_soft_cap(settings)
        ),
    )[name]
    hours = apply_overrides(plan.hours, forced)
    summary = schedule_summary([total * 100 for total in totals], hours)

    def ore(value: float | None) -> float | None:
        return None if value is None else round(value, 4)

    return s.PreviewResponse(
        day=request.day,
        date=day_date(request.day),
        published=bool(totals),
        hours=hours,
        summary=s.PreviewSummary(
            hours_on=summary.hours_on,
            average_on_price=ore(summary.average_on_price),
            day_average_price=ore(summary.day_average_price),
            longest_break=summary.longest_break,
        ),
        warnings=list(plan.warnings),
        cutoff=mode_cutoff(request, totals, Prices(api_dict, settings=settings)),
        forced=forced_list(forced, len(hours)),
        moved=moved_out(plan.moved),
    )


_DRAFT = "\x00draft"  # key of an unnamed draft; never a stored appliance name


def _with_draft(
    settings: dict[str, Any], request: s.PreviewRequest
) -> tuple[str, dict[str, Any]]:
    """Settings with the draft in place of (or next to) the stored appliances."""
    appliances = dict(settings.get("Appliances", {}))
    name = request.name if request.name is not None else _DRAFT
    stored = appliances.get(name, {})
    power = request.power_kw if request.power_kw is not None else stored.get("Power")
    priority = request.priority or stored.get("Priority", 1)
    appliances[name] = {
        **_mode_toml(request),
        "Power": float(power or 0.0),
        "Priority": int(priority),
    }
    return name, {**settings, "Appliances": appliances}


# Manual hour overrides -------------------------------------------------------


def _day_overrides_out(store: OverrideStore, name: str, day: s.Day) -> s.DayOverrides:
    the_date = day_date(day)
    forced = store.for_day(name, the_date, today=now().date())
    return s.DayOverrides(
        day=day,
        date=the_date,
        hours=[
            s.HourOverride(hour=hour, state=state)
            for hour, state in sorted(forced.items())
        ],
    )


def _require_appliance(settings: dict[str, Any], name: str) -> None:
    if name not in settings.get("Appliances", {}):
        raise SettingsConflictError(404, f"Appliance '{name}' not found")


def appliance_overrides(settings: dict[str, Any], name: str) -> s.ApplianceOverrides:
    """An appliance's manual overrides for today and tomorrow."""
    _require_appliance(settings, name)
    store = OverrideStore()
    return s.ApplianceOverrides(
        name=name,
        today=_day_overrides_out(store, name, "today"),
        tomorrow=_day_overrides_out(store, name, "tomorrow"),
    )


def set_override(
    settings: dict[str, Any],
    name: str,
    day: s.Day,
    hour: int,
    request: s.OverrideRequest,
) -> s.ApplianceOverrides:
    """Force one hour on or off, or clear it ("auto").

    `hour` is the position in the day's price list (DST days have 23 or 25).
    Today's current and past hours cannot be changed (422).
    """
    _require_appliance(settings, name)
    tz = settings_timezone(settings)
    the_date = day_date(day)
    if not 0 <= hour < hours_in_day(the_date, tz):
        raise SettingsConflictError(422, f"Hour {hour} is not in {the_date}")
    if day == "today" and hour <= hour_index(now(), tz):
        raise SettingsConflictError(
            422, "The current hour and past hours cannot be overridden"
        )
    value = None if request.state == "auto" else request.state
    OverrideStore().set_hour(name, the_date, hour, value, today=now().date())
    return appliance_overrides(settings, name)


def clear_overrides(
    settings: dict[str, Any], name: str, day: s.Day
) -> s.ApplianceOverrides:
    """Clear an appliance's manual overrides for the day.

    Today's current and past hours are kept, as a single PUT cannot change
    them either (PDS-082).
    """
    _require_appliance(settings, name)
    current = now()
    keep = hour_index(current, settings_timezone(settings)) if day == "today" else None
    OverrideStore().clear_day(
        name, day_date(day), today=current.date(), keep_through=keep
    )
    return appliance_overrides(settings, name)


# Settings --------------------------------------------------------------------

_settings_write_lock = threading.Lock()


class SettingsConflictError(Exception):
    """A write that clashes with what is stored (duplicate or missing name)."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def token_configured() -> bool:
    # tibber_connection stores a missing token as the string "None".
    return os.environ.get("TIBBER_TOKEN") not in (None, "", "None")


def stored_token() -> str | None:
    """The configured token, for redaction only; never put it in a response."""
    return os.environ["TIBBER_TOKEN"] if token_configured() else None


def appliance_out(name: str, appliance: dict[str, Any]) -> s.ApplianceSettings:
    return s.ApplianceSettings(
        name=name,
        **mode_fields(appliance).model_dump(),
        power_kw=float(appliance["Power"]),
        priority=int(appliance["Priority"]),
    )


def _rates_out(rates: dict[str, Any]) -> s.GridRates:
    return s.GridRates(day=float(rates["Day"]), night=float(rates["Night"]))


def _rates_in(rates: s.GridRates) -> dict[str, float]:
    return {"Day": rates.day, "Night": rates.night}


def grid_rent_out(grid: dict[str, Any]) -> s.GridRentSettings:
    periods = [
        s.TariffPeriod(
            valid_from=str(period["ValidFrom"]),  # type: ignore[arg-type]
            night_start=int(period.get("NightStart", DEFAULT_NIGHT_START)),
            night_end=int(period.get("NightEnd", DEFAULT_NIGHT_END)),
            jan_mar=_rates_out(period["JanMar"]),
            apr_dec=_rates_out(period["AprDec"]),
        )
        for period in grid.get("Periods", []) or []
    ]
    return s.GridRentSettings(
        base=s.SeasonRates(
            jan_mar=_rates_out(grid["JanMar"]), apr_dec=_rates_out(grid["AprDec"])
        ),
        periods=sorted(periods, key=lambda p: p.valid_from),
    )


def power_limit_out(settings: dict[str, Any]) -> s.PowerLimitSettings:
    section = _settings_section(settings)
    active = float(section.get("MaxPower", 0.0))
    if active > 0:
        return s.PowerLimitSettings(enabled=True, budget_kw=active)
    remembered = float(section.get("PowerBudget", 0.0))
    return s.PowerLimitSettings(enabled=False, budget_kw=remembered)


def stagger_out(settings: dict[str, Any]) -> s.StaggerSettings:
    section = _settings_section(settings)
    return s.StaggerSettings(
        enabled=bool(section.get("Stagger", False)),
        tolerance=float(section.get("StaggerTolerance", DEFAULT_STAGGER_TOLERANCE)),
        baseline_kw=float(section.get("BaselineKw", 0.0)),
    )


def set_stagger(stagger: s.StaggerSettings) -> s.StaggerSettings:
    def mutate(data: dict[str, Any]) -> None:
        data["Settings"]["Stagger"] = stagger.enabled
        data["Settings"]["StaggerTolerance"] = stagger.tolerance
        data["Settings"]["BaselineKw"] = stagger.baseline_kw

    return stagger_out(update_settings(mutate))


def capacity_margin_limit_kw(config: CapacityConfig) -> float | None:
    """The lowest first-step bound of any tariff period.

    A margin at or above it gives a soft cap of 0 in that step, which PDS-101
    reads as "no capacity cap"; the UI keeps margins below it instead.
    """
    bounds = [p.Steps[0].UpToKw for p in config.Periods if p.Steps[0].UpToKw]
    return float(min(bounds)) if bounds else None


def capacity_settings_out(settings: dict[str, Any]) -> s.CapacitySettings:
    config = capacity_config(settings)
    today = now().date()
    current = period_for(config, today)
    later = [p.ValidFrom for p in config.Periods if p.ValidFrom > today]
    return s.CapacitySettings(
        protect=config.ProtectCapacityStep,
        margin_kw=config.MarginKw,
        margin_limit_kw=capacity_margin_limit_kw(config),
        tariff_valid_from=current.ValidFrom if current else None,
        next_tariff_from=min(later) if later else None,
    )


def set_capacity(update: s.CapacityUpdate) -> s.CapacitySettings:
    """Only ProtectCapacityStep and MarginKw change; the tariff periods stay."""

    def mutate(data: dict[str, Any]) -> None:
        limit = capacity_margin_limit_kw(capacity_config(data))
        if limit is not None and update.margin_kw >= limit:
            raise ValueError(
                f"margin_kw must be below the lowest capacity step ({limit:g} kW)"
            )
        section = data["Settings"].setdefault("Capacity", {})
        section["ProtectCapacityStep"] = update.protect
        section["MarginKw"] = update.margin_kw

    return capacity_settings_out(update_settings(mutate))


def history_settings_out(settings: dict[str, Any]) -> s.HistorySettings:
    section = _settings_section(settings)
    return s.HistorySettings(
        recording=bool(section.get("HistoryRecording", True)),
        retention_months=int(
            section.get("HistoryRetentionMonths", DEFAULT_RETENTION_MONTHS)
        ),
    )


def set_history(update: s.HistoryUpdate) -> s.HistorySettings:
    def mutate(data: dict[str, Any]) -> None:
        data["Settings"]["HistoryRecording"] = update.recording
        data["Settings"]["HistoryRetentionMonths"] = update.retention_months

    return history_settings_out(update_settings(mutate))


def price_settings_out(settings: dict[str, Any]) -> s.PriceSettings:
    section = _settings_section(settings)
    return s.PriceSettings(
        include_grid_rent=bool(section.get("IncludeGridRent", True)),
        norgespris_rate=float(section.get("NorgesprisRate", 50.0)),
        energy_source=price_source(settings),
    )


def settings_out(settings: dict[str, Any]) -> s.SettingsResponse:
    return s.SettingsResponse(
        appliances=[
            appliance_out(name, appliance)
            for name, appliance in settings.get("Appliances", {}).items()
        ],
        power_limit=power_limit_out(settings),
        price=price_settings_out(settings),
        grid_rent=grid_rent_out(_settings_section(settings).get("GridRent", {})),
        tibber=s.TibberTokenStatus(token_configured=token_configured()),
        stagger=stagger_out(settings),
        capacity=capacity_settings_out(settings),
        history=history_settings_out(settings),
    )


def update_settings(mutate: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    """Read, change and write settings.toml as one step.

    The configuration module validates and writes; settings.toml stays the
    single store. Raises `SettingsConflictError` from `mutate` unchanged.
    """
    with _settings_write_lock:
        data = load_settings_file(PATH_SETTINGS)
        mutate(data)
        save_settings_now(data, PATH_SETTINGS)
        return data


def _appliance_fields(appliance: s.ApplianceSettings) -> dict[str, Any]:
    mode = _mode_toml(appliance)
    return {
        "Setpoint": mode.pop("Setpoint"),
        "Power": appliance.power_kw,
        "Priority": appliance.priority,
        **mode,
    }


def add_appliance(appliance: s.ApplianceSettings) -> s.ApplianceSettings:
    def mutate(data: dict[str, Any]) -> None:
        appliances = data.setdefault("Appliances", {})
        if appliance.name in appliances:
            raise SettingsConflictError(
                409, f"Appliance '{appliance.name}' already exists"
            )
        appliances[appliance.name] = _appliance_fields(appliance)

    data = update_settings(mutate)
    return appliance_out(appliance.name, data["Appliances"][appliance.name])


def edit_appliance(name: str, appliance: s.ApplianceSettings) -> s.ApplianceSettings:
    """Update an appliance in place; a different body name renames it.

    Keys this API does not know (for modes added later) are kept; a stored
    HoursPerDay or window limit is dropped when the body has none.
    """

    def mutate(data: dict[str, Any]) -> None:
        appliances = data.setdefault("Appliances", {})
        if name not in appliances:
            raise SettingsConflictError(404, f"Appliance '{name}' not found")
        if appliance.name != name and appliance.name in appliances:
            raise SettingsConflictError(
                409, f"Appliance '{appliance.name}' already exists"
            )
        kept = {k: v for k, v in appliances[name].items() if k not in _OPTIONAL_KEYS}
        merged = {**kept, **_appliance_fields(appliance)}
        data["Appliances"] = {
            (appliance.name if key == name else key): (merged if key == name else value)
            for key, value in appliances.items()
        }

    data = update_settings(mutate)
    return appliance_out(appliance.name, data["Appliances"][appliance.name])


def remove_appliance(name: str) -> None:
    def mutate(data: dict[str, Any]) -> None:
        appliances = data.setdefault("Appliances", {})
        if name not in appliances:
            raise SettingsConflictError(404, f"Appliance '{name}' not found")
        del appliances[name]

    update_settings(mutate)


def set_power_limit(limit: s.PowerLimitSettings) -> s.PowerLimitSettings:
    """MaxPower 0 is how settings.toml spells "limiting off".

    The budget is always kept in PowerBudget, so disabling keeps it for the next
    enable. A disable with budget_kw 0 leaves the remembered budget alone.
    """

    def mutate(data: dict[str, Any]) -> None:
        data["Settings"]["MaxPower"] = limit.budget_kw if limit.enabled else 0.0
        if limit.budget_kw > 0:
            data["Settings"]["PowerBudget"] = limit.budget_kw

    return power_limit_out(update_settings(mutate))


def set_price_settings(price: s.PriceSettings) -> s.PriceSettings:
    def mutate(data: dict[str, Any]) -> None:
        data["Settings"]["IncludeGridRent"] = price.include_grid_rent
        data["Settings"]["NorgesprisRate"] = price.norgespris_rate
        data["Settings"]["UseNorgespris"] = price.energy_source == "norgespris"

    return price_settings_out(update_settings(mutate))


def set_grid_rent(grid: s.GridRentSettings) -> s.GridRentSettings:
    periods = [
        {
            "ValidFrom": period.valid_from.isoformat(),
            "NightStart": period.night_start,
            "NightEnd": period.night_end,
            "JanMar": _rates_in(period.jan_mar),
            "AprDec": _rates_in(period.apr_dec),
        }
        for period in sorted(grid.periods, key=lambda p: p.valid_from)
    ]

    def mutate(data: dict[str, Any]) -> None:
        grid_rent: dict[str, Any] = {
            "JanMar": _rates_in(grid.base.jan_mar),
            "AprDec": _rates_in(grid.base.apr_dec),
        }
        if periods:
            grid_rent["Periods"] = periods
        data["Settings"]["GridRent"] = grid_rent

    data = update_settings(mutate)
    return grid_rent_out(data["Settings"]["GridRent"])


async def check_token(token: str | None) -> bool:
    """Ask Tibber whether a token works; `None` checks the stored token."""
    candidate = stored_token() if token is None else token
    if not candidate:
        return False
    return bool(await TibberConnection(candidate).check_token_validity())


async def replace_token(token: str) -> bool:
    """Store the token only when Tibber accepts it; return whether it did."""
    if not await check_token(token):
        return False
    save_api_key(token)
    return True


# Status ----------------------------------------------------------------------


def build_status(
    settings: dict[str, Any],
    state: AppState,
    tibber: TibberRealtimeConnection | None,
) -> s.StatusResponse:
    current = now()
    fetched_at, api_dict = PriceFile().cached()
    current_cache = cache_is_current(fetched_at)
    prices = Prices(api_dict, settings=settings)
    today_ok = current_cache and bool(prices.spot_prices("today"))
    tomorrow_ok = current_cache and bool(prices.spot_prices("tomorrow"))

    configured = token_configured()
    if not configured:
        api_state = "no_token"
    elif today_ok:
        api_state = "ok"
    else:
        api_state = "stale"

    connected = bool(tibber and tibber.subscription_status)
    power_w = int(tibber.power_reading) if tibber else None
    last_reading_at = getattr(tibber, "last_reading_at", None) if tibber else None
    reading_age = (
        (current - last_reading_at).total_seconds() if last_reading_at else None
    )

    limit = power_limit_out(settings)
    headroom = (
        int(limit.budget_kw * 1000 - power_w)
        if limit.enabled and power_w is not None
        else None
    )
    event = state.last_limiting_event
    return s.StatusResponse(
        version=app_version(),
        tibber_api=s.TibberApiStatus(
            state=api_state,
            token_configured=configured,
            prices_fetched_at=fetched_at,
            today_prices=today_ok,
            tomorrow_prices=tomorrow_ok,
        ),
        subscription=s.SubscriptionStatus(
            connected=connected,
            power_w=power_w,
            last_reading_at=last_reading_at,
            reading_age_s=reading_age,
        ),
        power=s.PowerStatus(
            limiting_enabled=limit.enabled,
            budget_kw=limit.budget_kw,
            power_w=power_w,
            headroom_w=headroom,
            last_limiting_event=(
                s.LimitingEventOut(
                    at=event.at,
                    power_w=event.power_w,
                    budget_kw=event.budget_kw,
                    held_off=list(event.held_off),
                )
                if event
                else None
            ),
        ),
        tomorrow=s.TomorrowStatus(
            published=tomorrow_ok,
            published_at=fetched_at if tomorrow_ok else None,
            expected_at=datetime.combine(current.date(), TOMORROW_REFRESH_TIME),
        ),
        last_decision_at=state.last_decision_at,
    )
