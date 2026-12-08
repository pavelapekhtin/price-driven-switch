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
"""

import math
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise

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
