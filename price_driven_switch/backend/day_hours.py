"""Hours of a local calendar day as Tibber lists them, DST days included.

Tibber publishes one price per real hour from local midnight, so a day's price
list has 23 entries when clocks spring forward and 25 when they fall back. The
current hour's position in that list is the number of whole hours elapsed since
local midnight, not the wall-clock hour (PDS-073).

Times elsewhere in the service are naive local time; a naive moment is read as
wall time in the configured `Settings.Timezone` (its `fold` picks the second
pass through a repeated hour, as `datetime.now()` sets it).
"""

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "Europe/Oslo"
ONE_HOUR = timedelta(hours=1)


def settings_timezone(settings: dict[str, Any]) -> ZoneInfo:
    """The home's time zone from settings.toml (`Settings.Timezone`)."""
    name = (settings.get("Settings") or {}).get("Timezone") or DEFAULT_TIMEZONE
    return ZoneInfo(name)


def hour_index(moment: datetime, tz: ZoneInfo) -> int:
    """Position of `moment`'s hour in its local day's hourly price list."""
    local = moment.replace(tzinfo=tz) if moment.tzinfo is None else moment
    local = local.astimezone(tz)
    midnight = datetime.combine(local.date(), time(), tzinfo=tz)
    # Through UTC: subtracting datetimes that share a tzinfo is wall-clock math.
    elapsed = local.astimezone(UTC) - midnight.astimezone(UTC)
    return int(elapsed // ONE_HOUR)


def current_hour_index(tz: ZoneInfo) -> int:
    """Position of the current hour in today's hourly price list."""
    return hour_index(datetime.now(), tz)


def hours_in_day(day: date, tz: ZoneInfo) -> int:
    """Real hours in the local day: 23, 24 or 25."""
    start = datetime.combine(day, time(), tzinfo=tz).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time(), tzinfo=tz)
    return int((end.astimezone(UTC) - start) // ONE_HOUR)


def hour_starts(day: date, tz: ZoneInfo, hours: int | None = None) -> list[datetime]:
    """Naive local start time of each position in the day's hourly price list.

    `hours` defaults to the real length of the day; positions past it continue
    into the next day. The second pass through a repeated hour has fold=1.
    """
    count = hours_in_day(day, tz) if hours is None else hours
    start = datetime.combine(day, time(), tzinfo=tz).astimezone(UTC)
    return [
        (start + index * ONE_HOUR).astimezone(tz).replace(tzinfo=None)
        for index in range(count)
    ]


def clock_hours(day: date, tz: ZoneInfo, hours: int | None = None) -> list[int]:
    """Local clock hour of each position in the day's hourly price list.

    [0, 1, 3, ...] when clocks spring forward, [0, 1, 2, 2, 3, ...] when they
    fall back (PDS-075).
    """
    return [start.hour for start in hour_starts(day, tz, hours)]
