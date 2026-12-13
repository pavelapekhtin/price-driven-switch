"""Request and response models for the /api/ui/ endpoints used by the new frontend.

Field names are snake_case so the OpenAPI schema maps cleanly to a TypeScript
client. Prices are in øre/kWh, power in W, budgets in kW. Nothing here ever
carries the Tibber token.
"""

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Day = Literal["today", "tomorrow"]
PriceSource = Literal["spot", "norgespris"]
ApplianceMode = Literal["price_limit", "cheapest_hours"]
# price_limit mode: within_limit / above_limit, the hour's price is inside /
# outside the appliance's price limit. cheapest_hours mode: cheapest_hours /
# not_cheapest_hours, the hour is / is not among the hours the scheduler chose.
# held_off (either mode): the schedule says on but power limiting keeps it off.
# forced_on / forced_off (either mode): a manual hour override decides (PDS-052).
# window_minimum / window_maximum (price_limit mode): the price rule alone says
# off / on, but the appliance's day or night window minimum / maximum overrides.
StateReason = Literal[
    "within_limit",
    "above_limit",
    "cheapest_hours",
    "not_cheapest_hours",
    "held_off",
    "window_minimum",
    "window_maximum",
    "forced_on",
    "forced_off",
]
# A manual hour override (PDS-052): the hour is forced on or off.
ForcedState = Literal["on", "off"]
# Window limits that cannot all be met (backend/scheduler.py): minimums above
# hours_per_day (minimums win), caps below it (caps win), or a minimum larger
# than its window (the window is filled). With Stagger on (PDS-092): some of
# the appliance's hours are still above the target cap (over_cap).
ScheduleWarning = Literal[
    "minimums_exceed_total",
    "caps_below_total",
    "minimum_exceeds_window",
    "over_cap",
]
LogLevel = Literal["DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL"]
LogCategory = Literal["SWITCH", "SYSTEM", "TIBBER", "OTHER"]
LogCategoryFilter = Literal["ALL", "SWITCH", "SYSTEM", "TIBBER", "OTHER"]


# Prices ----------------------------------------------------------------------


class HourPrice(BaseModel):
    hour: int
    start: dt.datetime
    energy: float = Field(description="Energy price (spot or Norgespris), øre/kWh")
    grid_rent: float = Field(
        description="Grid-rent rate for the hour, øre/kWh, whether or not included"
    )
    total: float = Field(
        description="Price the switch logic uses: energy plus grid rent when "
        "include_grid_rent, otherwise energy; øre/kWh"
    )
    night: bool = Field(description="Hour falls in the tariff's night window")
    grid_rate: Literal["day", "night"] = Field(
        description="Grid rate that applies (weekends and holidays: night)"
    )


class NightWindow(BaseModel):
    start: int
    end: int


class PricesResponse(BaseModel):
    day: Day
    date: dt.date
    published: bool = Field(description="Prices for this day are available")
    tomorrow_published: bool = Field(
        description="Tibber has published tomorrow's spot prices"
    )
    stale: bool = Field(description="The price cache is not from today")
    fetched_at: dt.datetime | None
    price_source: PriceSource
    norgespris_rate: float
    include_grid_rent: bool
    night_window: NightWindow
    hours: list[HourPrice]


# Schedule --------------------------------------------------------------------


class ModeFields(BaseModel):
    """The appliance's mode and its parameters, shared by settings and preview."""

    mode: ApplianceMode = "price_limit"
    setpoint: float = Field(
        ge=0,
        le=1,
        description="Share of the day's price range; ignored in cheapest_hours",
    )
    hours_per_day: int | None = Field(
        default=None,
        ge=1,
        le=24,
        description="On-hours per day; required in cheapest_hours, else ignored",
    )
    spread: float = Field(
        default=0.5,
        ge=0,
        le=1,
        description="cheapest_hours only: 0 = the cheapest hours, 1 = evenly "
        "spread; with window limits it applies inside each window",
    )
    day_min_hours: int = Field(
        default=0, ge=0, le=24, description="At least this many on-hours in the day"
    )
    day_max_hours: int | None = Field(
        default=None,
        ge=0,
        le=24,
        description="At most this many in the day; None = no cap",
    )
    night_min_hours: int = Field(
        default=0,
        ge=0,
        le=24,
        description="At least this many on-hours in the tariff's night window",
    )
    night_max_hours: int | None = Field(
        default=None,
        ge=0,
        le=24,
        description="At most this many at night; None = no cap",
    )

    @model_validator(mode="after")
    def hours_when_cheapest(self) -> "ModeFields":
        if self.mode == "cheapest_hours" and self.hours_per_day is None:
            raise ValueError("hours_per_day is required in cheapest_hours mode")
        for low, high in (
            (self.day_min_hours, self.day_max_hours),
            (self.night_min_hours, self.night_max_hours),
        ):
            if high is not None and low > high:
                raise ValueError("a window's minimum hours exceed its maximum")
        return self


class CurrentState(BaseModel):
    on: bool = Field(description="State after power limiting (last decision)")
    price_on: bool = Field(description="State the mode's schedule alone gives")
    reason: StateReason
    next_change: dt.datetime | None = Field(
        description="Start of the next hour whose scheduled state differs"
    )


class MovedHour(BaseModel):
    """With Stagger on: an hour the appliance would run on its own but gave up
    to avoid overlapping other appliances (PDS-092)."""

    hour: int = Field(description="Position in the day's hourly price list")
    avoided: list[str] = Field(description="Appliances on in that hour")


class ApplianceSchedule(BaseModel):
    name: str
    mode: ApplianceMode
    setpoint: float
    hours_per_day: int | None
    spread: float
    day_min_hours: int
    day_max_hours: int | None
    night_min_hours: int
    night_max_hours: int | None
    cutoff: float | None = Field(
        description="Price at the appliance's limit for the day, øre/kWh; "
        "None in cheapest_hours mode"
    )
    hours: list[bool] = Field(
        description="Scheduled on/off per hour, manual overrides applied"
    )
    forced: list[ForcedState | None] = Field(
        description="Manual override per hour; None where the mode decides"
    )
    warnings: list[ScheduleWarning] = Field(
        description="Window limits that could not all be met on this day"
    )
    moved: list[MovedHour] = Field(
        description="Hours moved away to avoid overlap (Stagger on); else empty"
    )
    current: CurrentState | None = Field(description="Only for today")


class ScheduleResponse(BaseModel):
    day: Day
    date: dt.date
    published: bool
    appliances: list[ApplianceSchedule]


class HourOverride(BaseModel):
    hour: int = Field(
        ge=0,
        le=24,
        description="Position in the day's hourly price list (the clock hour "
        "except on DST days, which have 23 or 25 positions)",
    )
    state: ForcedState


class PreviewRequest(ModeFields):
    """Draft appliance settings to preview; nothing is saved."""

    setpoint: float = Field(default=0.5, ge=0, le=1)
    day: Day = "today"
    overrides: list[HourOverride] = Field(
        default_factory=list,
        description="Draft manual overrides for the day, applied over the mode",
    )
    name: str | None = Field(
        default=None,
        description="The appliance the draft is for; with Stagger on the "
        "preview is its share of the joint schedule, the stored settings of "
        "the other appliances included",
    )
    power_kw: float | None = Field(
        default=None, ge=0, description="Draft power; default: the stored one"
    )
    priority: int | None = Field(
        default=None, ge=1, description="Draft priority; default: the stored one"
    )


class PreviewSummary(BaseModel):
    hours_on: int
    average_on_price: float | None = Field(description="øre/kWh")
    day_average_price: float | None = Field(description="øre/kWh")
    longest_break: int = Field(
        description="Longest run of off-hours, the run across midnight counted "
        "as one (the plan repeats daily)"
    )


class PreviewResponse(BaseModel):
    day: Day
    date: dt.date
    published: bool
    hours: list[bool]
    summary: PreviewSummary
    warnings: list[ScheduleWarning]
    cutoff: float | None = Field(
        description="Price at the draft setpoint for the day, øre/kWh; None in "
        "cheapest_hours mode or without prices"
    )
    forced: list[ForcedState | None] = Field(
        description="Draft manual override per hour; None where the mode decides"
    )
    moved: list[MovedHour] = Field(
        description="Hours moved away to avoid overlap (Stagger on); else empty"
    )


# Manual hour overrides -------------------------------------------------------


class DayOverrides(BaseModel):
    day: Day
    date: dt.date
    hours: list[HourOverride] = Field(description="Forced hours, in order")


class ApplianceOverrides(BaseModel):
    name: str
    today: DayOverrides
    tomorrow: DayOverrides


class OverrideRequest(BaseModel):
    state: Literal["on", "off", "auto"] = Field(
        description="Force the hour on or off, or auto to clear the override"
    )


# Settings --------------------------------------------------------------------


class ApplianceSettings(ModeFields):
    name: str = Field(min_length=1)
    power_kw: float = Field(ge=0)
    priority: int = Field(ge=1, description="1 is switched off first when limiting")


class PowerLimitSettings(BaseModel):
    enabled: bool
    budget_kw: float = Field(ge=0)

    @model_validator(mode="after")
    def budget_when_enabled(self) -> "PowerLimitSettings":
        if self.enabled and self.budget_kw <= 0:
            raise ValueError("budget_kw must be above 0 when limiting is enabled")
        return self


class PriceSettings(BaseModel):
    include_grid_rent: bool
    norgespris_rate: float = Field(ge=0, description="øre/kWh")
    energy_source: PriceSource


class GridRates(BaseModel):
    day: float = Field(ge=0)
    night: float = Field(ge=0)


class SeasonRates(BaseModel):
    jan_mar: GridRates
    apr_dec: GridRates


class TariffPeriod(BaseModel):
    valid_from: dt.date
    night_start: int = Field(ge=0, le=23)
    night_end: int = Field(ge=0, le=23)
    jan_mar: GridRates
    apr_dec: GridRates


class GridRentSettings(BaseModel):
    base: SeasonRates = Field(
        description="Tariff before the first period (night 22-06)"
    )
    periods: list[TariffPeriod]


class TibberTokenStatus(BaseModel):
    token_configured: bool


class StaggerSettings(BaseModel):
    """Joint scheduling of cheapest_hours appliances (PDS-092)."""

    enabled: bool
    tolerance: float = Field(
        ge=0,
        le=1,
        description="Share of the day's price range within which hours count "
        "as equally cheap, so appliances may alternate between them",
    )
    baseline_kw: float = Field(
        ge=0,
        description="Untracked load; the target cap is the power budget minus it",
    )


class CapacityUpdate(BaseModel):
    """Capacity-step protection (PDS-050, PDS-103); the tariff is not edited here."""

    protect: bool = Field(description="Settings.Capacity.ProtectCapacityStep")
    margin_kw: float = Field(
        ge=0,
        le=5,
        description="Settings.Capacity.MarginKw; must also stay below margin_limit_kw",
    )


class CapacitySettings(BaseModel):
    protect: bool = Field(description="Settings.Capacity.ProtectCapacityStep")
    margin_kw: float = Field(description="Settings.Capacity.MarginKw")
    margin_limit_kw: float | None = Field(
        description="Margins must stay below this: the lowest step bound of any "
        "tariff period (none: no tariff)"
    )
    tariff_valid_from: dt.date | None = Field(
        description="ValidFrom of the tariff period in force today (none: no tariff)"
    )
    next_tariff_from: dt.date | None = Field(
        description="ValidFrom of the next tariff period, if one is configured"
    )


class HistoryUpdate(BaseModel):
    """Consumption history recording (PDS-039, PDS-103)."""

    recording: bool = Field(description="Settings.HistoryRecording")
    retention_months: int = Field(
        ge=1, le=36, description="Settings.HistoryRetentionMonths"
    )


class HistorySettings(BaseModel):
    recording: bool = Field(description="Settings.HistoryRecording")
    retention_months: int = Field(description="Settings.HistoryRetentionMonths")


class SettingsResponse(BaseModel):
    appliances: list[ApplianceSettings]
    power_limit: PowerLimitSettings
    price: PriceSettings
    grid_rent: GridRentSettings
    tibber: TibberTokenStatus
    stagger: StaggerSettings
    capacity: CapacitySettings
    history: HistorySettings


class TokenCheckRequest(BaseModel):
    token: str | None = Field(
        default=None, description="Token to check; omit to check the stored one"
    )


class TokenCheckResult(BaseModel):
    valid: bool


class TokenReplaceRequest(BaseModel):
    token: str = Field(min_length=1)


class TokenReplaceResult(BaseModel):
    token_configured: bool
    valid: bool
    restart_required: bool = Field(
        description=(
            "Whether the service must restart to use the new token; always false"
            " now that the token is applied live"
        )
    )


# Status ----------------------------------------------------------------------


class TibberApiStatus(BaseModel):
    state: Literal["ok", "stale", "no_token"]
    token_configured: bool
    prices_fetched_at: dt.datetime | None
    today_prices: bool
    tomorrow_prices: bool


class SubscriptionStatus(BaseModel):
    connected: bool
    power_w: int | None
    last_reading_at: dt.datetime | None
    reading_age_s: float | None


class LimitingEventOut(BaseModel):
    at: dt.datetime
    power_w: int
    budget_kw: float
    held_off: list[str]


class PowerStatus(BaseModel):
    limiting_enabled: bool
    budget_kw: float
    power_w: int | None
    headroom_w: int | None
    last_limiting_event: LimitingEventOut | None


class TomorrowStatus(BaseModel):
    published: bool
    published_at: dt.datetime | None = Field(
        description="When the cache picked up tomorrow's prices"
    )
    expected_at: dt.datetime = Field(
        description="When the service next fetches if tomorrow is missing"
    )


class StatusResponse(BaseModel):
    version: str = Field(description="App version running in this process")
    tibber_api: TibberApiStatus
    subscription: SubscriptionStatus
    power: PowerStatus
    tomorrow: TomorrowStatus
    last_decision_at: dt.datetime | None


# Logs ------------------------------------------------------------------------


class LogLine(BaseModel):
    time: dt.datetime | None
    level: str
    category: LogCategory
    message: str


class LogsResponse(BaseModel):
    file_found: bool
    lines: list[LogLine]
