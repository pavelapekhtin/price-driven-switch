"""Capacity tariff (kapasitetsledd) awareness (PDS-050), phase 1, backend only.

Norwegian grid companies bill a monthly capacity step from the highest hourly
average power values of the month. BKK's rule: the average of the three
highest hours on three different days of the same month. An hour's kWh is its
average kW, so the consumption history (PDS-039) gives the values directly.

Config: ``Settings.Capacity`` in settings.toml, all optional (files without it
load unchanged and get the defaults below)::

    [Settings.Capacity]
    ProtectCapacityStep = false   # the soft cap, off by default
    MarginKw = 1.0
    [[Settings.Capacity.Periods]] # dated like the grid-rent periods (PDS-036)
    ValidFrom = 2027-01-01
    Peaks = 3                     # how many peaks are averaged
    OnePerDay = true              # at most one peak per day
    Steps = [{UpToKw = 2, PricePerMonth = 200}, ..., {PricePerMonth = 9000}]

The period with the latest ``ValidFrom`` on or before a date applies; before
the first period there is no tariff. Prices are kr per month including VAT.

Assumptions (not stated by BKK): an average of exactly a step's upper bound
falls in that (lower) step, so 5.0 kW is step 2 and 10.0 kW step 3; night and
weekend hours count fully; the month is the local calendar month.

The functions here are pure; `api/capacity_services.py` feeds them from the
history store and applies the soft cap.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from itertools import pairwise
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, model_validator

HourValue = tuple[datetime, float | None]  # (aware hour start, average kW)


class CapacityStep(BaseModel):
    """A step up to and including `UpToKw`; no bound on the open top step."""

    UpToKw: float | None = Field(default=None, gt=0)
    PricePerMonth: float = Field(..., ge=0)


class CapacityPeriod(BaseModel):
    ValidFrom: date
    Peaks: int = Field(default=3, ge=1, le=10)
    OnePerDay: bool = True
    Steps: list[CapacityStep] = Field(..., min_length=1)

    @model_validator(mode="after")
    def steps_rise(self) -> "CapacityPeriod":
        bounds = [step.UpToKw for step in self.Steps]
        if any(bound is None for bound in bounds[:-1]):
            raise ValueError("only the last capacity step may be open-ended")
        closed = [bound for bound in bounds if bound is not None]
        if any(b <= a for a, b in pairwise(closed)):
            raise ValueError("capacity step bounds must rise")
        return self


def _bkk(valid_from: date, prices: list[float]) -> CapacityPeriod:
    bounds: list[float | None] = [2, 5, 10, 15, 20, 25, 50, 75, 100, None]
    return CapacityPeriod(
        ValidFrom=valid_from,
        Steps=[
            CapacityStep(UpToKw=bound, PricePerMonth=price)
            for bound, price in zip(bounds, prices, strict=True)
        ],
    )


# BKK private customers, kr/month including VAT (bkk.no, read 2026-12-13).
BKK_2026 = _bkk(
    date(2026, 1, 1), [155, 250, 415, 600, 770, 940, 1800, 2650, 3500, 6900]
)
BKK_2027 = _bkk(
    date(2027, 1, 1), [200, 325, 550, 1000, 1350, 1700, 2050, 3975, 5950, 9000]
)


class CapacityConfig(BaseModel):
    ProtectCapacityStep: bool = False
    MarginKw: float = Field(default=1.0, ge=0)
    Periods: list[CapacityPeriod] = Field(
        default_factory=lambda: [BKK_2026.model_copy(), BKK_2027.model_copy()]
    )


def capacity_config(settings: dict[str, Any]) -> CapacityConfig:
    """`Settings.Capacity` from a settings.toml dict, defaults when missing."""
    section = (settings.get("Settings") or {}).get("Capacity") or {}
    return CapacityConfig.model_validate(section)


def period_for(config: CapacityConfig, day: date) -> CapacityPeriod | None:
    valid = [p for p in config.Periods if p.ValidFrom <= day]
    return max(valid, key=lambda p: p.ValidFrom) if valid else None


@dataclass(frozen=True)
class StepInfo:
    index: int  # 1-based
    lower_kw: float
    upper_kw: float | None
    price_per_month: float


def _step(steps: list[CapacityStep], position: int) -> StepInfo:
    lower = steps[position - 1].UpToKw if position > 0 else 0.0
    return StepInfo(
        index=position + 1,
        lower_kw=float(lower or 0.0),
        upper_kw=steps[position].UpToKw,
        price_per_month=steps[position].PricePerMonth,
    )


def step_for(steps: list[CapacityStep], kw: float) -> StepInfo:
    """The step an average of `kw` falls in; the upper bound is inclusive."""
    for position, step in enumerate(steps):
        if step.UpToKw is None or kw <= step.UpToKw:
            return _step(steps, position)
    return _step(steps, len(steps) - 1)


def all_steps(steps: list[CapacityStep]) -> list[StepInfo]:
    """Every step with its lower and upper bound, lowest first."""
    return [_step(steps, position) for position in range(len(steps))]


def step_above(steps: list[CapacityStep], step: StepInfo) -> StepInfo | None:
    return _step(steps, step.index) if step.index < len(steps) else None


def step_below(steps: list[CapacityStep], step: StepInfo) -> StepInfo | None:
    return _step(steps, step.index - 2) if step.index > 1 else None


@dataclass(frozen=True)
class DayPeak:
    day: date  # local date
    start: datetime  # aware hour start
    kw: float


def _peaks(hours: Iterable[HourValue], tz: ZoneInfo, one_per_day: bool) -> list:
    """Candidate peaks: each day's highest hour, or every hour. Nulls skipped."""
    candidates: list[DayPeak] = []
    daily: dict[date, DayPeak] = {}
    for start, kw in hours:
        if kw is None:
            continue
        peak = DayPeak(start.astimezone(tz).date(), start, float(kw))
        if not one_per_day:
            candidates.append(peak)
        elif peak.day not in daily or peak.kw > daily[peak.day].kw:
            daily[peak.day] = peak
    return candidates if not one_per_day else list(daily.values())


def month_peaks(
    hours: Iterable[HourValue], tz: ZoneInfo, count: int, one_per_day: bool
) -> list[DayPeak]:
    """The `count` peaks the step is taken from, highest first.

    `hours` are one month's values (DST days have 23 or 25 of them; the local
    date groups them). Fewer days than `count` give fewer peaks.
    """
    ranked = sorted(_peaks(hours, tz, one_per_day), key=lambda p: (-p.kw, p.start))
    return ranked[:count]


def peak_average(peaks: list[DayPeak]) -> float | None:
    """Mean of the peaks; with fewer than the rule's count, of those there are."""
    return sum(p.kw for p in peaks) / len(peaks) if peaks else None


def free_level(
    hours: Iterable[HourValue],
    tz: ZoneInfo,
    today: date,
    count: int,
    one_per_day: bool,
) -> float:
    """The hourly kW today can reach without raising the month's peak average.

    One peak per day: today's own peak so far, or the `count`-th highest peak of
    the other days if that is higher (0 when there are fewer other days).
    Without the day rule: the `count`-th highest hour of the month so far.
    """
    candidates = _peaks(hours, tz, one_per_day)
    if not one_per_day:
        ranked = sorted((p.kw for p in candidates), reverse=True)
        return ranked[count - 1] if len(ranked) >= count else 0.0
    today_peak = max((p.kw for p in candidates if p.day == today), default=0.0)
    others = sorted((p.kw for p in candidates if p.day != today), reverse=True)
    third = others[count - 1] if len(others) >= count else 0.0
    return max(today_peak, third)


def projected_hour_kw(
    mean_so_far_kw: float | None, elapsed: float, power_now_kw: float
) -> float:
    """The hour's average if the power now held to its end.

    `elapsed` is the share of the hour gone (0-1). Early in the hour this is
    mostly the power now, so a few samples cannot swing it.
    """
    if mean_so_far_kw is None:
        return power_now_kw
    elapsed = min(max(elapsed, 0.0), 1.0)
    return mean_so_far_kw * elapsed + power_now_kw * (1 - elapsed)


def soft_cap_kw(step: StepInfo, margin_kw: float) -> float | None:
    """The step's upper bound minus the margin; none for the open top step."""
    if step.upper_kw is None:
        return None
    return max(0.0, step.upper_kw - margin_kw)


def effective_limit_kw(max_power_kw: float, soft_cap: float | None) -> float:
    """The power budget with the soft cap: min(MaxPower, cap).

    MaxPower 0 means power limiting is off; then the soft cap alone is the
    budget. Without a soft cap MaxPower is returned unchanged.

    A soft cap of 0 or less (margin at or above the step bound, free level 0)
    counts as no capacity cap, not as a 0 kW budget: callers read a 0 limit as
    "limiting off", which would drop MaxPower limiting too (PDS-101).
    """
    if soft_cap is None or soft_cap <= 0:
        return max_power_kw
    return min(max_power_kw, soft_cap) if max_power_kw > 0 else soft_cap
