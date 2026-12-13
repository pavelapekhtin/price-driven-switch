"""SQLite consumption history in the config volume (PDS-039).

Every hour is keyed by its UTC start instant, so the 25-hour autumn day keeps
both 02:00 hours and the 23-hour spring day has no phantom 02:00.
"""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from price_driven_switch.backend.history_store import (
    ApplianceHour,
    ConsumptionHour,
    HistoryStore,
    RealtimeHour,
    hour_key,
    hour_start,
    local_day_hour_starts,
    retention_cutoff,
)

pytestmark = pytest.mark.unit

OSLO = ZoneInfo("Europe/Oslo")


@pytest.fixture
def store(tmp_path: Path) -> HistoryStore:
    return HistoryStore(str(tmp_path / "history.sqlite3"))


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def test_hour_key_is_the_utc_start_instant() -> None:
    local = datetime(2026, 12, 7, 14, 0, tzinfo=OSLO)
    assert hour_key(local) == "2026-12-07T13:00:00Z"


def test_hour_key_rejects_naive_times() -> None:
    with pytest.raises(ValueError):
        hour_key(datetime(2026, 12, 7, 14))


def test_hour_start_floors_in_local_time() -> None:
    moment = datetime(2026, 12, 7, 14, 37, 12, tzinfo=UTC)
    assert hour_start(moment, OSLO) == utc(2026, 12, 7, 14)


def test_hour_start_tells_the_two_repeated_hours_apart() -> None:
    # 2026-10-25: 02:00-03:00 local happens twice (00:00Z and 01:00Z).
    first = hour_start(utc(2026, 10, 25, 0, 30), OSLO)
    second = hour_start(utc(2026, 10, 25, 1, 30), OSLO)
    assert first == utc(2026, 10, 25, 0)
    assert second == utc(2026, 10, 25, 1)


def test_local_day_has_23_and_25_hour_starts_on_dst_days() -> None:
    assert len(local_day_hour_starts(date(2026, 3, 29), OSLO)) == 23
    assert len(local_day_hour_starts(date(2026, 10, 25), OSLO)) == 25
    assert len(local_day_hour_starts(date(2026, 12, 7), OSLO)) == 24


def test_consumption_upsert_is_idempotent(store: HistoryStore) -> None:
    rows = [ConsumptionHour(utc(2026, 12, 7, h), 1.0 + h, 2.0) for h in range(3)]
    store.upsert_consumption(rows)
    store.upsert_consumption(rows)
    assert store.consumption() == rows


def test_consumption_upsert_replaces_a_corrected_value(store: HistoryStore) -> None:
    store.upsert_consumption([ConsumptionHour(utc(2026, 12, 7, 1), 1.0, None)])
    store.upsert_consumption([ConsumptionHour(utc(2026, 12, 7, 1), 1.4, 3.0)])
    assert store.consumption() == [ConsumptionHour(utc(2026, 12, 7, 1), 1.4, 3.0)]


@pytest.mark.parametrize(
    ("day", "hours"), [(date(2026, 3, 29), 23), (date(2026, 10, 25), 25)]
)
def test_dst_days_store_every_real_hour(
    store: HistoryStore, day: date, hours: int
) -> None:
    starts = local_day_hour_starts(day, OSLO)
    store.upsert_consumption([ConsumptionHour(s, 1.0, None) for s in starts])
    assert len(store.consumption()) == hours


def test_consumption_range_filter(store: HistoryStore) -> None:
    store.upsert_consumption(
        [ConsumptionHour(utc(2026, 12, d, 0), 1.0, None) for d in range(1, 6)]
    )
    got = store.consumption(since=utc(2026, 12, 2), until=utc(2026, 12, 4))
    assert [row.start.day for row in got] == [2, 3]


def test_latest_consumption_hour(store: HistoryStore) -> None:
    assert store.latest_consumption_start() is None
    store.upsert_consumption(
        [ConsumptionHour(utc(2026, 12, 7, h), 1.0, None) for h in (3, 1, 2)]
    )
    assert store.latest_consumption_start() == utc(2026, 12, 7, 3)


def test_appliance_hours_merge_by_decision_count(store: HistoryStore) -> None:
    start = utc(2026, 12, 7, 13)
    # Before a restart: 3 decisions, 1 on. After: 1 decision, on.
    store.merge_appliance_hours([ApplianceHour(start, "Boiler", 1 / 3, 3, 1.5)])
    store.merge_appliance_hours([ApplianceHour(start, "Boiler", 1.0, 1, 1.5)])
    assert store.appliance_hours() == [ApplianceHour(start, "Boiler", 0.5, 4, 1.5)]


def test_realtime_hours_merge_max_and_weighted_mean(store: HistoryStore) -> None:
    start = utc(2026, 12, 7, 13)
    store.merge_realtime_hours([RealtimeHour(start, 4000.0, 2000.0, 10)])
    store.merge_realtime_hours([RealtimeHour(start, 3000.0, 1000.0, 30)])
    assert store.realtime_hours() == [RealtimeHour(start, 4000.0, 1250.0, 40)]


def test_prune_drops_rows_before_the_cutoff_in_every_table(
    store: HistoryStore,
) -> None:
    old, new = utc(2025, 1, 1), utc(2026, 12, 1)
    for start in (old, new):
        store.upsert_consumption([ConsumptionHour(start, 1.0, None)])
        store.merge_appliance_hours([ApplianceHour(start, "Boiler", 1.0, 1, 1.5)])
        store.merge_realtime_hours([RealtimeHour(start, 1.0, 1.0, 1)])
    store.prune(utc(2026, 1, 1))
    assert [r.start for r in store.consumption()] == [new]
    assert [r.start for r in store.appliance_hours()] == [new]
    assert [r.start for r in store.realtime_hours()] == [new]


def test_meta_values_round_trip(store: HistoryStore) -> None:
    assert store.get_meta("last_consumption_sync") is None
    store.set_meta("last_consumption_sync", "2026-12-07T13:00:00Z")
    assert store.get_meta("last_consumption_sync") == "2026-12-07T13:00:00Z"


def test_reading_a_missing_file_is_empty_and_creates_nothing(tmp_path: Path) -> None:
    path = tmp_path / "absent.sqlite3"
    store = HistoryStore(str(path))
    assert store.consumption() == []
    assert store.counts() == {"consumption": 0, "appliance": 0, "realtime": 0}
    assert not path.exists()


def test_retention_cutoff_counts_calendar_months() -> None:
    now = utc(2026, 12, 13, 10)
    assert retention_cutoff(now, 13) == utc(2025, 11, 13, 10)
    # A day past the end of the target month clamps to its last day.
    assert retention_cutoff(utc(2026, 3, 31), 1) == utc(2026, 2, 28)
    assert retention_cutoff(now, 1) < now - timedelta(days=27)
