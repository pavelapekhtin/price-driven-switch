"""Month-to-date capacity state from the history store (PDS-050).

Feeds the pure functions in `backend/capacity.py`:

- finished hours of the local month: Tibber consumption (kWh = average kW),
  or for hours Tibber has not synced yet (it syncs once a day) the mean of the
  realtime samples recorded for that hour;
- the running hour: the mean of its realtime samples so far (`HourRecorder`).

`capacity_guard` is the "protect the step" budget for `limit_power`; it is
None, and reads nothing, unless `Settings.Capacity.ProtectCapacityStep` is on.
The step it protects comes from finished hours only: the month's peak
average, or, while the month has fewer peaks than the rule counts, the higher
of that and the previous month's average (so the first hours of a month do
not pick a needlessly low step). With no data at all there is no cap.

The budget is max(soft cap, free level): the soft cap (step bound minus
margin), but never below the level today can reach without raising the
month's peak average (`free_level`), so an hour below the month's
third-highest day peak is never restricted. The budget holds for the whole
hour whatever the power now (it does not switch back to MaxPower once power
was trimmed), so appliances do not flap between trim and reserve.

Never calls Tibber, never writes.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from price_driven_switch.api import capacity_schemas as c
from price_driven_switch.backend.capacity import (
    CapacityConfig,
    CapacityPeriod,
    DayPeak,
    HourValue,
    all_steps,
    capacity_config,
    free_level,
    month_peaks,
    peak_average,
    period_for,
    projected_hour_kw,
    soft_cap_kw,
    step_above,
    step_below,
    step_for,
)
from price_driven_switch.backend.day_hours import settings_timezone
from price_driven_switch.backend.history_recorder import HourRecorder
from price_driven_switch.backend.history_store import HistoryStore, hour_start

ONE_HOUR = timedelta(hours=1)


def now() -> datetime:
    return datetime.now(UTC)


def history_store() -> HistoryStore:
    return HistoryStore()


def _month_start(moment: datetime, tz: ZoneInfo) -> datetime:
    local = moment.astimezone(tz)
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _previous_month_start(month_start: datetime, tz: ZoneInfo) -> datetime:
    last_day = (month_start - timedelta(days=1)).date()
    return datetime(last_day.year, last_day.month, 1, tzinfo=tz)


def _hours(store: HistoryStore, since: datetime, until: datetime) -> list[HourValue]:
    """Hourly kW in [since, until): consumption, else the realtime mean."""
    values: dict[datetime, float] = {
        row.start: row.mean_w / 1000
        for row in store.realtime_hours(since=since, until=until)
    }
    for row in store.consumption(since=since, until=until):
        values[row.start] = row.kwh
    return sorted(values.items())


def month_hours(store: HistoryStore, tz: ZoneInfo, moment: datetime) -> list[HourValue]:
    """The finished hours of `moment`'s local month before its running hour."""
    return _hours(store, _month_start(moment, tz), hour_start(moment, tz))


@dataclass(frozen=True)
class CapacityGuard:
    soft_cap_kw: float  # step upper bound minus margin
    free_level_kw: float
    budget_kw: float  # max(soft_cap_kw, free_level_kw), what limit_power gets
    projected_kw: float
    applies: bool  # the projected hour exceeds the budget (informational)


@dataclass(frozen=True)
class _Reference:
    period: CapacityPeriod
    config: CapacityConfig
    hours: list[HourValue]
    cap_kw: float
    free_level_kw: float

    @property
    def budget_kw(self) -> float:
        return max(self.cap_kw, self.free_level_kw)


def _reference(
    settings: dict[str, Any],
    store: HistoryStore,
    moment: datetime,
    data_until: datetime | None = None,
) -> _Reference | None:
    """The protected step's soft cap from finished hours; None when off.

    `moment` picks the tariff period and the month; `data_until` (default the
    start of `moment`'s hour) ends the hours read, for a moment in the future.
    """
    config = capacity_config(settings)
    if not config.ProtectCapacityStep:
        return None
    tz = settings_timezone(settings)
    period = period_for(config, moment.astimezone(tz).date())
    if period is None:
        return None
    until = min(hour_start(moment, tz), data_until or hour_start(moment, tz))
    hours = _hours(store, _month_start(moment, tz), until)
    peaks = month_peaks(hours, tz, period.Peaks, period.OnePerDay)
    levels = [peak_average(peaks)]
    if len(peaks) < period.Peaks:
        start = _month_start(moment, tz)
        previous = _hours(store, _previous_month_start(start, tz), min(start, until))
        levels.append(
            peak_average(month_peaks(previous, tz, period.Peaks, period.OnePerDay))
        )
    known = [level for level in levels if level is not None]
    if not known:
        return None
    cap = soft_cap_kw(step_for(period.Steps, max(known)), config.MarginKw)
    if cap is None:
        return None
    level = free_level(
        hours, tz, moment.astimezone(tz).date(), period.Peaks, period.OnePerDay
    )
    return _Reference(period, config, hours, cap, level)


def stagger_soft_cap(
    settings: dict[str, Any], store: HistoryStore, moment: datetime
) -> float | None:
    """The budget for the stagger target (a day plan: no hour condition)."""
    reference = _reference(settings, store, moment)
    return reference.budget_kw if reference else None


def tomorrow_stagger_soft_cap(
    settings: dict[str, Any], store: HistoryStore, moment: datetime
) -> float | None:
    """The stagger budget for tomorrow's plan, as known at `moment` (PDS-102).

    The soft cap (step bound minus margin) of the step protected at tomorrow's
    local midnight: tomorrow's tariff period and month (a new month starts from
    the previous month's peaks), from the hours finished by `moment`. No free
    level: today's is about today's peak and must not raise tomorrow's budget.
    The live switches recompute the budget each hour with that day's free
    level, so tomorrow's real budget can only be the same or looser.
    """
    tz = settings_timezone(settings)
    tomorrow = moment.astimezone(tz).date() + timedelta(days=1)
    midnight = datetime(tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=tz)
    reference = _reference(settings, store, midnight, hour_start(moment, tz))
    return reference.cap_kw if reference else None


def capacity_guard(
    settings: dict[str, Any],
    store: HistoryStore,
    recorder: HourRecorder,
    power_now_w: float,
    moment: datetime,
) -> CapacityGuard | None:
    reference = _reference(settings, store, moment)
    if reference is None:
        return None
    tz = settings_timezone(settings)
    start = hour_start(moment, tz)
    projected = projected_hour_kw(
        recorder.mean_kw(start), (moment - start) / ONE_HOUR, power_now_w / 1000
    )
    return CapacityGuard(
        soft_cap_kw=reference.cap_kw,
        free_level_kw=reference.free_level_kw,
        budget_kw=reference.budget_kw,
        projected_kw=projected,
        applies=projected > reference.budget_kw,
    )


def current_soft_cap(
    settings: dict[str, Any], recorder: HourRecorder, power_now_w: float
) -> float | None:
    """The capacity budget `limit_power` uses now; None when protection is off."""
    guard = capacity_guard(settings, history_store(), recorder, power_now_w, now())
    return guard.budget_kw if guard else None


def current_stagger_soft_cap(settings: dict[str, Any]) -> float | None:
    return stagger_soft_cap(settings, history_store(), now())


def current_tomorrow_stagger_soft_cap(settings: dict[str, Any]) -> float | None:
    return tomorrow_stagger_soft_cap(settings, history_store(), now())


def _step_out(info: Any) -> c.CapacityStepOut | None:
    if info is None:
        return None
    return c.CapacityStepOut(
        index=info.index,
        lower_kw=info.lower_kw,
        upper_kw=info.upper_kw,
        price_per_month=info.price_per_month,
    )


def _peak_out(peak: DayPeak, live_start: datetime, tz: ZoneInfo) -> c.CapacityPeakOut:
    return c.CapacityPeakOut(
        day=peak.day,
        start=peak.start.astimezone(tz),
        kw=peak.kw,
        live=peak.start == live_start,
    )


def capacity_summary(
    settings: dict[str, Any],
    store: HistoryStore,
    recorder: HourRecorder,
    moment: datetime,
) -> c.CapacityResponse:
    """Month-to-date peaks (the running hour included), step and headroom."""
    tz = settings_timezone(settings)
    config = capacity_config(settings)
    today: date = moment.astimezone(tz).date()
    period = period_for(config, today)
    live_start = hour_start(moment, tz)
    hours = month_hours(store, tz, moment)
    live = recorder.mean_kw(live_start)
    if live is not None:
        hours = [*hours, (live_start, live)]
    count = period.Peaks if period else 3
    one_per_day = period.OnePerDay if period else True
    peaks = month_peaks(hours, tz, count, one_per_day)
    average = peak_average(peaks)
    step = above = below = None
    if period is not None and average is not None:
        step = step_for(period.Steps, average)
        above = step_above(period.Steps, step)
        below = step_below(period.Steps, step)
    return c.CapacityResponse(
        month=moment.astimezone(tz).strftime("%Y-%m"),
        protect=config.ProtectCapacityStep,
        margin_kw=config.MarginKw,
        tariff_valid_from=period.ValidFrom if period else None,
        peak_count=count,
        one_per_day=one_per_day,
        peaks=[_peak_out(p, live_start, tz) for p in peaks],
        average_kw=average,
        complete=len(peaks) >= count,
        step=_step_out(step),
        headroom_up_kw=(
            step.upper_kw - average
            if step and step.upper_kw is not None and average is not None
            else None
        ),
        headroom_down_kw=(
            average - step.lower_kw if step and below and average is not None else None
        ),
        next_step_extra_per_month=(
            above.price_per_month - step.price_per_month if step and above else None
        ),
        lower_step_saving_per_month=(
            step.price_per_month - below.price_per_month if step and below else None
        ),
        soft_cap_kw=soft_cap_kw(step, config.MarginKw) if step else None,
        steps=[_step_out(s) for s in all_steps(period.Steps)] if period else [],
    )


def build_capacity(
    settings: dict[str, Any], recorder: HourRecorder
) -> c.CapacityResponse:
    return capacity_summary(settings, history_store(), recorder, now())
