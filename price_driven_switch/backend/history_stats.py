"""Pure aggregation over the consumption history (PDS-039).

Inputs are hours keyed by their aware UTC start (see `history_store`); weekday
and hour buckets are taken in local time here, at read time. An hourly kWh
value is the average kW of that hour, so the two are used interchangeably.

Gaps are never filled: an hour with no row contributes nothing, so a missing
day lowers a bucket's sample count but cannot drag its median or peaks down.

DST: the bucket is the local clock hour, so on the 25-hour autumn day both
02:00 hours land in the 02 bucket (two samples) and the 23-hour spring day adds
nothing to it.
"""

import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from price_driven_switch.backend.history_store import (
    ApplianceHour,
    ConsumptionHour,
    RealtimeHour,
)

Hour = tuple[datetime, float]  # (aware start, kW)


@dataclass(frozen=True)
class ProfileCell:
    weekday: int  # 0 = Monday
    hour: int  # local clock hour 0-23
    samples: int
    mean_kw: float
    median_kw: float
    p90_kw: float
    p95_kw: float
    max_kw: float


@dataclass(frozen=True)
class Peak:
    start: datetime
    kw: float


@dataclass(frozen=True)
class MonthPeaks:
    month: str  # local "YYYY-MM"
    peaks: list[Peak]  # the top hour of each of the highest days, highest first
    mean_top_kw: float


def percentile(values: list[float], q: float) -> float:
    """The q-th percentile (0-100), linear between closest ranks."""
    if not values:
        raise ValueError("percentile of no values")
    ordered = sorted(values)
    rank = (len(ordered) - 1) * q / 100
    low, high = math.floor(rank), math.ceil(rank)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def weekday_hour_profile(hours: Iterable[Hour], tz: ZoneInfo) -> list[ProfileCell]:
    """Typical and peak kW per local weekday and clock hour, cells with data."""
    buckets: dict[tuple[int, int], list[float]] = defaultdict(list)
    for start, kw in hours:
        moment = start.astimezone(tz)
        buckets[(moment.weekday(), moment.hour)].append(kw)
    return [
        ProfileCell(
            weekday=weekday,
            hour=hour,
            samples=len(values),
            mean_kw=sum(values) / len(values),
            median_kw=percentile(values, 50),
            p90_kw=percentile(values, 90),
            p95_kw=percentile(values, 95),
            max_kw=max(values),
        )
        for (weekday, hour), values in sorted(buckets.items())
    ]


def baseline_hours(
    consumption: Iterable[ConsumptionHour], appliances: Iterable[ApplianceHour]
) -> list[Hour]:
    """Whole-home kW minus the nominal kW of the appliances that were on.

    An appliance's share of the hour it was decided on (`on_share`) scales its
    nominal power. Hours without any appliance record (the app was offline or
    recording was off) are left out: what was on is unknown. Never below 0.
    """
    switched: dict[datetime, float] = defaultdict(float)
    for row in appliances:
        switched[row.start] += row.power_kw * row.on_share
    return [
        (row.start, max(0.0, row.kwh - switched[row.start]))
        for row in consumption
        if row.start in switched
    ]


def _month(start: datetime, tz: ZoneInfo) -> str:
    return start.astimezone(tz).strftime("%Y-%m")


def monthly_peaks(
    hours: Iterable[Hour], tz: ZoneInfo, top: int = 3
) -> list[MonthPeaks]:
    """Per local month, the highest hour of each of the `top` highest days.

    One hour per day, as capacity tariffs count it (the mean of the three
    highest daily peaks in a month).
    """
    daily: dict[date, Peak] = {}
    for start, kw in hours:
        day = start.astimezone(tz).date()
        if day not in daily or kw > daily[day].kw:
            daily[day] = Peak(start, kw)
    months: dict[str, list[Peak]] = defaultdict(list)
    for peak in daily.values():
        months[_month(peak.start, tz)].append(peak)
    result = []
    for month in sorted(months):
        peaks = sorted(months[month], key=lambda p: (-p.kw, p.start))[:top]
        result.append(
            MonthPeaks(
                month=month,
                peaks=peaks,
                mean_top_kw=sum(p.kw for p in peaks) / len(peaks),
            )
        )
    return result


def monthly_realtime_max_kw(
    rows: Iterable[RealtimeHour], tz: ZoneInfo
) -> dict[str, float]:
    """The highest realtime power sample per local month, in kW."""
    result: dict[str, float] = {}
    for row in rows:
        month = _month(row.start, tz)
        result[month] = max(result.get(month, 0.0), row.max_w / 1000)
    return result
