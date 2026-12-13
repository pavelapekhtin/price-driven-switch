"""Cheapest-hours scheduler: which hours of one calendar day an appliance is on.

A pure function of the day's hourly total prices (energy plus grid rent, the
totals the UI shows), the hours per day N and the spread s. Published prices do
not change, so recomputing it every tick gives the same answer; nothing is
stored.

Spread is a limit L on the longest break, i.e. the longest run of off-hours
between two on-hours. Breaks are counted cyclically: the run before the first
on-hour and the run after the last one form one break across midnight, so a
plan repeated day after day never rests longer than L. With H hours in the day
(24, or 23/25 on DST days):

    L0 = H - N                  (s = 0: no limit, the N cheapest hours)
    L1 = ceil((H - N) / N)      (s = 1: the even layout)
    L  = floor(L0 - s * (L0 - L1) + 1/2)

L never grows as s grows. Among the layouts whose longest break is at most L
the cheapest is chosen exactly (dynamic programming, no greedy step). Ties go
to the earlier hour: of equally cheap layouts, the one whose hours sorted
ascending compare lowest wins. Prices are compared in micro-NOK so float noise
in the totals does not break ties.

Day and night window limits (PDS-051). The night window is the grid-rent
tariff's (backend/grid_rent.night_window_hours); the day window is the rest.
Each window may carry a minimum and a maximum number of on-hours:

- cheapest_hours (`cheapest_hours_in_windows`): every split of N into day and
  night hours that meets the limits is solved exactly, each window on its own
  with the spread applied inside it (the window's hours, in clock order, are
  treated as one cyclic sequence, the way a whole day is); the cheapest split
  wins, ties to the earlier hours. With no limit set the whole-day scheduler
  above runs unchanged.
- price_limit (`enforce_window_limits`): after the threshold decision, the
  cheapest off-hours of a window are added to meet its minimum and the dearest
  on-hours dropped to meet its maximum (ties: add earlier, drop later).

Impossible limits never raise: minimums win over the total
(`minimums_exceed_total`), caps win over the total (`caps_below_total`), and a
minimum larger than its window fills the window (`minimum_exceeds_window`).

Joint scheduling (PDS-092, `stagger_schedules`). With the global Stagger
setting on, the cheapest_hours appliances are scheduled together so they stop
all picking the same hours. They are placed one at a time, highest Priority
first (ties by name, so the order they are listed in never matters); each is
solved exactly as above (window limits and spread included) over its own cost
per hour:

    cost = price + tolerance * (max - min price of the day) * excess
    excess = share of the appliance's power that would go above the cap in
             that hour, given the load already placed (no cap: any overlap)

so an hour where it would push the known load over the cap is treated as up
to `tolerance` of the day's price range dearer. Hours within the tolerance of
each other therefore alternate, cheaper hours outside it still win. Overlap
of any size also breaks exact price ties (flat Norgespris days), ahead of the
earlier-hour rule. The known load is fixed first: other appliances' expected
hours (`FixedLoad`, the price_limit appliances) and every forced-on manual
override; each placed appliance then adds its hours. Hours that are still
above the cap give the `over_cap` warning; nothing raises. Hours an appliance
would have run on its own but gave up are reported as `MovedHour`s naming the
appliances it avoided. A lone appliance with nothing else placed always gets
its solo schedule.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import pairwise
from typing import Literal

_SCALE = 1_000_000  # prices compared as integers, micro-units


def max_gap(hours_per_day: int, spread: float, hours: int = 24) -> int:
    """The longest break L allowed for N on-hours at spread s (see module doc)."""
    _validate(hours_per_day, spread)
    if hours_per_day >= hours:
        return 0
    unlimited = hours - hours_per_day
    even = math.ceil(unlimited / hours_per_day)
    return math.floor(unlimited - spread * (unlimited - even) + 0.5)


def cheapest_hours(
    prices: list[float], hours_per_day: int, spread: float
) -> list[bool]:
    """On/off per hour for one day; an empty list when the day has no prices."""
    _validate(hours_per_day, spread)
    if not prices:
        return []
    if hours_per_day >= len(prices):
        return [True] * len(prices)
    limit = max_gap(hours_per_day, spread, hours=len(prices))
    scaled = tuple(round(price * _SCALE) for price in prices)
    chosen = set(_solve(scaled, hours_per_day, limit))
    return [hour in chosen for hour in range(len(prices))]


def longest_break(states: list[bool]) -> int:
    """Longest run of off-hours, counting the run across midnight as one."""
    on = [hour for hour, state in enumerate(states) if state]
    if not on:
        return len(states)
    gaps = [later - earlier - 1 for earlier, later in pairwise(on)]
    gaps.append(on[0] + len(states) - 1 - on[-1])
    return max(gaps)


@dataclass(frozen=True)
class ScheduleSummary:
    hours_on: int
    average_on_price: float | None
    day_average_price: float | None
    longest_break: int


def schedule_summary(prices: list[float], states: list[bool]) -> ScheduleSummary:
    """The numbers the appliance preview shows, in the prices' own unit."""
    on_prices = [price for price, on in zip(prices, states, strict=True) if on]
    return ScheduleSummary(
        hours_on=len(on_prices),
        average_on_price=sum(on_prices) / len(on_prices) if on_prices else None,
        day_average_price=sum(prices) / len(prices) if prices else None,
        longest_break=longest_break(states),
    )


ScheduleWarning = Literal[
    "minimums_exceed_total",
    "caps_below_total",
    "minimum_exceeds_window",
    "over_cap",
]


@dataclass(frozen=True)
class WindowLimits:
    """On-hour limits per window; a None maximum means no cap."""

    day_min: int = 0
    day_max: int | None = None
    night_min: int = 0
    night_max: int | None = None

    def __post_init__(self) -> None:
        for low, high in (
            (self.day_min, self.day_max),
            (self.night_min, self.night_max),
        ):
            if low < 0 or (high is not None and high < 0):
                raise ValueError("window limits must not be negative")
            if high is not None and low > high:
                raise ValueError("a window minimum must not exceed its maximum")

    @property
    def active(self) -> bool:
        return bool(self.day_min or self.night_min) or (
            self.day_max is not None or self.night_max is not None
        )


@dataclass(frozen=True)
class LimitedSchedule:
    hours: list[bool]
    warnings: tuple[ScheduleWarning, ...] = ()


def _windows(
    night: list[bool], limits: WindowLimits
) -> tuple[list[tuple[list[int], int, int]], list[ScheduleWarning]]:
    """[(hours, low, high)] for day and night, limits clamped to the window."""
    warnings: list[ScheduleWarning] = []
    windows = []
    for is_night, low, high in (
        (False, limits.day_min, limits.day_max),
        (True, limits.night_min, limits.night_max),
    ):
        hours = [hour for hour, n in enumerate(night) if n is is_night]
        size = len(hours)
        if low > size:
            warnings.append("minimum_exceeds_window")
            low = size
        high = size if high is None else min(high, size)
        windows.append((hours, low, max(low, high)))
    return windows, warnings


def cheapest_hours_in_windows(
    prices: list[float],
    night: list[bool],
    hours_per_day: int,
    spread: float,
    limits: WindowLimits,
) -> LimitedSchedule:
    """cheapest_hours with day/night limits; spread applies inside each window."""
    if not limits.active or not prices:
        return LimitedSchedule(cheapest_hours(prices, hours_per_day, spread))
    _validate(hours_per_day, spread)
    scaled = [round(price * _SCALE) for price in prices]
    return _limited_scaled(scaled, night, hours_per_day, spread, limits)


def _limited_scaled(
    scaled: list[int],
    night: list[bool],
    hours_per_day: int,
    spread: float,
    limits: WindowLimits,
) -> LimitedSchedule:
    """cheapest_hours_in_windows over integer costs (already scaled)."""
    if not scaled:
        return LimitedSchedule([])
    if not limits.active:
        if hours_per_day >= len(scaled):
            return LimitedSchedule([True] * len(scaled))
        limit = max_gap(hours_per_day, spread, hours=len(scaled))
        chosen = set(_solve(tuple(scaled), hours_per_day, limit))
        return LimitedSchedule([hour in chosen for hour in range(len(scaled))])
    windows, warnings = _windows(night, limits)
    (day, day_low, day_high), (nights, night_low, night_high) = windows
    total = hours_per_day
    if day_low + night_low > total:
        warnings.append("minimums_exceed_total")
        total = day_low + night_low
    elif day_high + night_high < total:
        warnings.append("caps_below_total")
        total = day_high + night_high
    best: Choice | None = None
    for day_count in range(
        max(day_low, total - night_high), min(day_high, total - night_low) + 1
    ):
        chosen = _in_window(scaled, day, day_count, spread) + _in_window(
            scaled, nights, total - day_count, spread
        )
        candidate = (sum(scaled[h] for h in chosen), tuple(sorted(chosen)))
        if best is None or candidate < best:
            best = candidate
    assert best is not None  # the clamped range is never empty
    chosen_set = set(best[1])
    return LimitedSchedule(
        [hour in chosen_set for hour in range(len(scaled))], tuple(warnings)
    )


def _in_window(
    scaled: list[int], hours: list[int], count: int, spread: float
) -> list[int]:
    """The `count` cheapest hours of a window under the spread limit."""
    if count == 0:
        return []
    if count >= len(hours):
        return list(hours)
    limit = max_gap(count, spread, hours=len(hours))
    local = _solve(tuple(scaled[h] for h in hours), count, limit)
    return [hours[i] for i in local]


def enforce_window_limits(
    prices: list[float], night: list[bool], states: list[bool], limits: WindowLimits
) -> LimitedSchedule:
    """price_limit states adjusted to the window limits (see module doc)."""
    result = list(states)
    if not limits.active or not prices:
        return LimitedSchedule(result)
    windows, warnings = _windows(night, limits)
    for hours, low, high in windows:
        on = [h for h in hours if result[h]]
        off = sorted((h for h in hours if not result[h]), key=lambda h: (prices[h], h))
        for hour in off[: max(0, low - len(on))]:
            result[hour] = True
        dearest = sorted(on, key=lambda h: (prices[h], h), reverse=True)
        for hour in dearest[: max(0, len(on) - high)]:
            result[hour] = False
    return LimitedSchedule(result, tuple(warnings))


# Joint scheduling (PDS-092) ------------------------------------------------

_OVERLAP_UNITS = 100  # overlap tie-break per hour, as a whole-number percent
_TIE_SCALE = 10_000  # > 25 hours x _OVERLAP_UNITS, keeps price first


@dataclass(frozen=True)
class StaggerAppliance:
    """A cheapest_hours appliance as the joint scheduler sees it.

    `forced` holds the day's manual overrides as (hour, on) pairs; they are
    applied over the result by the caller, here they only count as load.
    """

    name: str
    power_kw: float
    priority: int
    hours_per_day: int
    spread: float
    limits: WindowLimits = field(default_factory=WindowLimits)
    forced: tuple[tuple[int, bool], ...] = ()


@dataclass(frozen=True)
class FixedLoad:
    """An appliance whose hours are known and not moved (price_limit mode)."""

    name: str
    power_kw: float
    hours: tuple[bool, ...]


@dataclass(frozen=True)
class MovedHour:
    """An hour the appliance would run on its own but gave up to `avoided`."""

    hour: int
    avoided: tuple[str, ...]


@dataclass(frozen=True)
class StaggeredSchedule:
    hours: list[bool]
    warnings: tuple[ScheduleWarning, ...] = ()
    moved: tuple[MovedHour, ...] = ()


def stagger_schedules(
    prices: list[float],
    night: list[bool],
    appliances: Sequence[StaggerAppliance],
    *,
    cap_kw: float | None = None,
    tolerance: float = 0.0,
    fixed: Sequence[FixedLoad] = (),
) -> dict[str, StaggeredSchedule]:
    """Schedules for all cheapest_hours appliances together (see module doc).

    `cap_kw` is the target cap for the hourly sum of nominal power (None: no
    cap, any overlap is avoided within the tolerance); `tolerance` is a share
    of the day's price range. Hours are before manual overrides.
    """
    if not prices:
        return {a.name: StaggeredSchedule([]) for a in appliances}
    hours = len(prices)
    scaled = [round(price * _SCALE) for price in prices]
    band = tolerance * (max(scaled) - min(scaled))
    load = [0.0] * hours
    occupants: list[list[str]] = [[] for _ in range(hours)]

    def place(name: str, power: float, on_hours: set[int]) -> None:
        for hour in sorted(on_hours):
            load[hour] += power
            occupants[hour].append(name)

    for item in sorted(fixed, key=lambda f: f.name):
        place(item.name, item.power_kw, {h for h, on in enumerate(item.hours) if on})
    forced_on = {
        a.name: {h for h, on in a.forced if on and h < hours} for a in appliances
    }
    for a in sorted(appliances, key=lambda a: a.name):
        place(a.name, a.power_kw, forced_on[a.name])

    result: dict[str, StaggeredSchedule] = {}
    for a in sorted(appliances, key=lambda a: (-a.priority, a.name)):
        own = forced_on[a.name]
        others = [load[h] - (a.power_kw if h in own else 0.0) for h in range(hours)]
        costs = [
            (scaled[h] + round(band * _excess(others[h], a.power_kw, cap_kw)))
            * _TIE_SCALE
            + round(_OVERLAP_UNITS * _excess(others[h], a.power_kw, None))
            for h in range(hours)
        ]
        joint = _limited_scaled(costs, night, a.hours_per_day, a.spread, a.limits)
        solo = _limited_scaled(scaled, night, a.hours_per_day, a.spread, a.limits)
        forced = dict(a.forced)
        final = [forced.get(h, on) for h, on in enumerate(joint.hours)]
        warnings = list(joint.warnings)
        if cap_kw is not None and any(
            on and others[h] + a.power_kw > cap_kw + 1e-9 for h, on in enumerate(final)
        ):
            warnings.append("over_cap")
        moved = tuple(
            MovedHour(
                hour=h,
                avoided=tuple(sorted({n for n in occupants[h] if n != a.name})),
            )
            for h in range(hours)
            if solo.hours[h] and not joint.hours[h]
        )
        place(a.name, a.power_kw, {h for h, on in enumerate(final) if on} - own)
        result[a.name] = StaggeredSchedule(joint.hours, tuple(warnings), moved)
    return {a.name: result[a.name] for a in appliances}


def _excess(others: float, power: float, cap: float | None) -> float:
    """Share (0-1) of `power` that would go above `cap` on top of `others`;
    without a cap, the share that overlaps any other load."""
    if power <= 0:
        return 0.0
    over = others if cap is None else others + power - cap
    return min(1.0, max(0.0, over / power))


def _validate(hours_per_day: int, spread: float) -> None:
    if hours_per_day < 1:
        raise ValueError("hours_per_day must be at least 1")
    if not 0 <= spread <= 1:
        raise ValueError("spread must be between 0 and 1")


Choice = tuple[int, tuple[int, ...]]  # (total cost, hours ascending)


@lru_cache(maxsize=256)
def _solve(prices: tuple[int, ...], count: int, limit: int) -> tuple[int, ...]:
    """Cheapest `count` hours with every cyclic break <= `limit`.

    For each first on-hour f (the break before it, f hours, joins the break
    after the last on-hour), a backward DP over (last on-hour i, hours still
    to place k) picks the best continuation. Comparing (cost, hours) tuples
    makes cost decide and the earlier hour break ties.
    """
    hours = len(prices)
    best: Choice | None = None
    for first in range(min(limit, hours - 1) + 1):
        tail_room = limit - first  # off-hours allowed after the last on-hour
        # table[k][i]: best continuation placing k more hours after on-hour i.
        table: list[list[Choice | None]] = [
            [(0, ()) if hours - 1 - i <= tail_room else None for i in range(hours)]
        ]
        for k in range(1, count):
            row: list[Choice | None] = [None] * hours
            previous = table[k - 1]
            for i in range(first, hours):
                options = [
                    (prices[j] + rest[0], (j, *rest[1]))
                    for j in range(i + 1, min(i + 2 + limit, hours))
                    if (rest := previous[j]) is not None
                ]
                if options:
                    row[i] = min(options)
            table.append(row)
        continuation = table[count - 1][first]
        if continuation is None:
            continue
        candidate = (prices[first] + continuation[0], (first, *continuation[1]))
        if best is None or candidate < best:
            best = candidate
    if best is None:  # unreachable: the even layout always satisfies L1 <= L
        raise ValueError("no layout satisfies the spread limit")
    return best[1]
