"""Grid rent (nettleie) added on top of the spot price.

The grid-rent config (``Settings.GridRent``) holds a base tariff in the flat
layout ``{JanMar: {Day, Night}, AprDec: {Day, Night}}`` with the night window
22:00-06:00. It may also hold ``Periods``: a list of date-effective tariffs, each
``{ValidFrom, NightStart, NightEnd, JanMar: {...}, AprDec: {...}}``. For a given
hour the period with the latest ``ValidFrom`` on or before that date applies;
before the first period the base tariff applies. Weekends and Norwegian
holidays count as night all day in every period.
"""

from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from price_driven_switch.backend.day_hours import DEFAULT_TIMEZONE, hour_starts

DEFAULT_NIGHT_START = 22
DEFAULT_NIGHT_END = 6


def calculate_easter_sunday(year: int) -> datetime:
    """
    Calculate Easter Sunday for a given year using Meeus/Jones/Butcher algorithm.

    Args:
        year: The year to calculate Easter for

    Returns:
        datetime object representing Easter Sunday
    """
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month = (h + ell - 7 * m + 114) // 31
    day = ((h + ell - 7 * m + 114) % 31) + 1

    return datetime(year, month, day)


def get_easter_holidays(year: int) -> list[datetime]:
    """
    Get all Easter-related holidays for a given year.

    Args:
        year: The year to calculate holidays for

    Returns:
        List of datetime objects for Easter holidays
    """
    easter_sunday = calculate_easter_sunday(year)

    # Maundy Thursday (3 days before Easter Sunday)
    maundy_thursday = easter_sunday - timedelta(days=3)

    # Good Friday (2 days before Easter Sunday)
    good_friday = easter_sunday - timedelta(days=2)

    # Easter Monday (1 day after Easter Sunday)
    easter_monday = easter_sunday + timedelta(days=1)

    # Ascension Day (39 days after Easter Sunday)
    ascension_day = easter_sunday + timedelta(days=39)

    # Pentecost Sunday (49 days after Easter Sunday)
    pentecost_sunday = easter_sunday + timedelta(days=49)

    # Pentecost Monday (50 days after Easter Sunday)
    pentecost_monday = easter_sunday + timedelta(days=50)

    return [
        maundy_thursday,
        good_friday,
        easter_sunday,
        easter_monday,
        ascension_day,
        pentecost_sunday,
        pentecost_monday,
    ]


def is_weekend_or_holiday(date: datetime) -> bool:
    """Check if the given date is a weekend or holiday."""
    # Weekend check (Saturday = 5, Sunday = 6)
    if date.weekday() >= 5:
        return True

    # Fixed Norwegian holidays
    fixed_holidays = [
        (1, 1),  # New Year's Day (Nyttårsdag)
        (5, 1),  # Labor Day (Arbeidernes dag)
        (5, 17),  # Constitution Day (Grunnlovsdagen)
        (12, 25),  # Christmas Day (Juledag)
        (12, 26),  # Boxing Day (Andre juledag)
    ]

    # Check fixed holidays
    if (date.month, date.day) in fixed_holidays:
        return True

    # Check Easter-related holidays (movable feasts)
    easter_holidays = get_easter_holidays(date.year)
    return any(date.date() == holiday.date() for holiday in easter_holidays)


def is_night_time(
    hour: int,
    night_start: int = DEFAULT_NIGHT_START,
    night_end: int = DEFAULT_NIGHT_END,
) -> bool:
    """Check if the hour falls in the night window [night_start, night_end).

    The window wraps past midnight when night_start > night_end (e.g. 20-08).
    """
    if night_start > night_end:
        return hour >= night_start or hour < night_end
    return night_start <= hour < night_end


def _to_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def get_active_tariff(moment: datetime, grid_rent_config: dict) -> dict:
    """Return the tariff that applies at ``moment``.

    The result has ``ValidFrom`` (``None`` for the base tariff), ``NightStart``,
    ``NightEnd``, ``JanMar`` and ``AprDec``.
    """
    active: dict = {
        "ValidFrom": None,
        "NightStart": DEFAULT_NIGHT_START,
        "NightEnd": DEFAULT_NIGHT_END,
        "JanMar": grid_rent_config.get("JanMar"),
        "AprDec": grid_rent_config.get("AprDec"),
    }
    day = moment.date()
    for period in grid_rent_config.get("Periods", []) or []:
        valid_from = _to_date(period["ValidFrom"])
        if valid_from > day:
            continue
        if active["ValidFrom"] is not None and valid_from < active["ValidFrom"]:
            continue
        active = {
            "ValidFrom": valid_from,
            "NightStart": int(period.get("NightStart", DEFAULT_NIGHT_START)),
            "NightEnd": int(period.get("NightEnd", DEFAULT_NIGHT_END)),
            "JanMar": period["JanMar"],
            "AprDec": period["AprDec"],
        }
    return active


def night_window_hours(
    day: date, grid_rent_config: dict, hours: int = 24, tz: ZoneInfo | None = None
) -> list[bool]:
    """Per position in `day`'s price list: in the active tariff's night window.

    These are the scheduling windows for per-appliance day/night hour limits
    (PDS-051). Weekends and holidays charge the night rate all day but do not
    move the windows, so a day minimum stays meaningful on a Saturday. Each
    position is mapped to its local clock hour, so the windows stay on the clock
    on 23- and 25-hour DST days (PDS-075).
    """
    tariff = get_active_tariff(
        datetime.combine(day, datetime.min.time()), grid_rent_config
    )
    starts = hour_starts(day, tz or ZoneInfo(DEFAULT_TIMEZONE), hours)
    return [
        is_night_time(start.hour, tariff["NightStart"], tariff["NightEnd"])
        for start in starts
    ]


def get_grid_rent_rate(date: datetime, grid_rent_config: dict) -> float:
    """
    Get the grid rent rate for a specific date and time.

    Args:
        date: The datetime to check
        grid_rent_config: Configuration from settings (rates in øre/kWh)

    Returns:
        Grid rent rate in øre/kWh
    """
    tariff = get_active_tariff(date, grid_rent_config)

    # Determine season
    season = "JanMar" if date.month in [1, 2, 3] else "AprDec"

    # Determine if it's night/weekend or day
    night = is_night_time(date.hour, tariff["NightStart"], tariff["NightEnd"])
    if is_weekend_or_holiday(date) or night:
        rate_type = "Night"
    else:
        rate_type = "Day"

    return tariff[season][rate_type]


def add_grid_rent_to_prices(
    prices: list[float],
    date: datetime,
    grid_rent_config: dict,
    tz: ZoneInfo | None = None,
) -> list[float]:
    """
    Add grid rent to a list of hourly prices.

    Args:
        prices: List of hourly prices in NOK/kWh (kroner)
        date: The date for the price list; one price per real hour from local
            midnight (23 or 25 on DST days), each charged by its clock hour
        grid_rent_config: Grid rent configuration from settings (in øre/kWh)
        tz: Local time zone (default Europe/Oslo)

    Returns:
        List of prices with grid rent added (in NOK/kWh)
    """
    if not prices:
        return prices

    result = []
    starts = hour_starts(date.date(), tz or ZoneInfo(DEFAULT_TIMEZONE), len(prices))
    for price, hour_datetime in zip(prices, starts, strict=True):
        grid_rent_rate_ore = get_grid_rent_rate(hour_datetime, grid_rent_config)

        # Convert øre to kroner (divide by 100)
        grid_rent_rate_kroner = grid_rent_rate_ore / 100

        # Add grid rent to the price
        price_with_grid_rent = price + grid_rent_rate_kroner
        result.append(price_with_grid_rent)

    return result
