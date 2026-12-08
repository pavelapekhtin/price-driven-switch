"""Position of the current hour in the day's price list on DST days (PDS-073).

Europe/Oslo: 2027-03-28 springs forward (02:00 -> 03:00, a 23-hour day) and
2026-10-25 falls back (03:00 -> 02:00, a 25-hour day). Tibber publishes one
price per real hour, so after the change the clock hour is not the index.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from freezegun import freeze_time

from price_driven_switch.backend.day_hours import (
    current_hour_index,
    hour_index,
    settings_timezone,
)

pytestmark = pytest.mark.unit

OSLO = ZoneInfo("Europe/Oslo")


@pytest.mark.parametrize(
    ("moment", "index"),
    [
        (datetime(2026, 12, 8, 0, 10), 0),
        (datetime(2026, 12, 8, 14, 10), 14),
        (datetime(2026, 12, 8, 23, 59), 23),
        # Spring forward: 00, 01, then 03 is the third hour of the day.
        (datetime(2027, 3, 28, 1, 30), 1),
        (datetime(2027, 3, 28, 3, 30), 2),
        (datetime(2027, 3, 28, 23, 30), 22),
        # Fall back: 02 happens twice; the second 02 is the fourth hour.
        (datetime(2026, 10, 25, 2, 30), 2),
        (datetime(2026, 10, 25, 2, 30, fold=1), 3),
        (datetime(2026, 10, 25, 3, 30), 4),
        (datetime(2026, 10, 25, 23, 30), 24),
    ],
)
def test_hour_index_counts_real_hours_since_midnight(
    moment: datetime, index: int
) -> None:
    assert hour_index(moment, OSLO) == index


def test_hour_index_accepts_aware_moments() -> None:
    # 01:30 UTC on the spring day is 03:30 CEST.
    moment = datetime(2027, 3, 28, 1, 30, tzinfo=ZoneInfo("UTC"))
    assert hour_index(moment, OSLO) == 2


@pytest.mark.parametrize(
    ("frozen", "index"),
    [("2027-03-28 03:30", 2), ("2026-10-25 03:30", 4), ("2026-12-08 14:10", 14)],
)
def test_current_hour_index_reads_the_local_clock(frozen: str, index: int) -> None:
    with freeze_time(frozen):
        assert current_hour_index(OSLO) == index


def test_settings_timezone_defaults_to_oslo() -> None:
    assert settings_timezone({}) == OSLO
    assert settings_timezone({"Settings": {"Timezone": "UTC"}}) == ZoneInfo("UTC")
