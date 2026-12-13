"""Per-hour appliance decisions and realtime power summaries (PDS-039)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from price_driven_switch.backend.consumption import (
    ConsumptionPage,
    ConsumptionUnavailableError,
)
from price_driven_switch.backend.history_recorder import (
    HistoryRunner,
    HourRecorder,
    history_settings,
)
from price_driven_switch.backend.history_store import (
    ApplianceHour,
    ConsumptionHour,
    HistoryStore,
    RealtimeHour,
)

pytestmark = pytest.mark.unit

OSLO = ZoneInfo("Europe/Oslo")


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def states(**on: bool) -> pd.DataFrame:
    power = {"Boiler": 1.5, "Floor": 0.8}
    return pd.DataFrame(
        {
            "Power": [power[name] for name in on],
            "Priority": [1] * len(on),
            "on": list(on.values()),
        },
        index=list(on),
    )


@pytest.fixture
def store(tmp_path: Path) -> HistoryStore:
    return HistoryStore(str(tmp_path / "history.sqlite3"))


def test_history_settings_default_to_on_and_13_months() -> None:
    assert history_settings({"Settings": {}}) == (True, 13)
    assert history_settings(
        {"Settings": {"HistoryRecording": False, "HistoryRetentionMonths": 6}}
    ) == (False, 6)


def test_decisions_are_written_when_the_hour_changes(store: HistoryStore) -> None:
    recorder = HourRecorder()
    recorder.observe_decision(
        utc(2026, 12, 7, 13, 5), OSLO, states(Boiler=True, Floor=True)
    )
    recorder.observe_decision(
        utc(2026, 12, 7, 13, 35), OSLO, states(Boiler=False, Floor=True)
    )
    recorder.flush(store, utc(2026, 12, 7, 13, 59), OSLO)
    assert store.appliance_hours() == []  # the hour is not over yet
    recorder.flush(store, utc(2026, 12, 7, 14, 0, 5), OSLO)
    start = utc(2026, 12, 7, 13)
    assert store.appliance_hours() == [
        ApplianceHour(start, "Boiler", 0.5, 2, 1.5),
        ApplianceHour(start, "Floor", 1.0, 2, 0.8),
    ]
    # Flushed rows are not written twice.
    recorder.flush(store, utc(2026, 12, 7, 15), OSLO)
    assert len(store.appliance_hours()) == 2


def test_realtime_samples_become_hourly_max_and_mean(store: HistoryStore) -> None:
    recorder = HourRecorder()
    for minute, watts in ((0, 1000), (20, 5000), (40, 3000)):
        recorder.observe_power(utc(2026, 12, 7, 13, minute), OSLO, watts)
    recorder.flush(store, utc(2026, 12, 7, 14, 1), OSLO)
    assert store.realtime_hours() == [
        RealtimeHour(utc(2026, 12, 7, 13), 5000.0, 3000.0, 3)
    ]


def test_shutdown_flush_writes_the_current_hour_and_merges_after_restart(
    store: HistoryStore,
) -> None:
    before = HourRecorder()
    before.observe_decision(utc(2026, 12, 7, 13, 5), OSLO, states(Boiler=True))
    before.flush(store, utc(2026, 12, 7, 13, 10), OSLO, include_current=True)
    after = HourRecorder()
    after.observe_decision(utc(2026, 12, 7, 13, 50), OSLO, states(Boiler=False))
    after.flush(store, utc(2026, 12, 7, 14, 1), OSLO)
    assert store.appliance_hours() == [
        ApplianceHour(utc(2026, 12, 7, 13), "Boiler", 0.5, 2, 1.5)
    ]


def test_the_repeated_autumn_hour_records_two_rows(store: HistoryStore) -> None:
    recorder = HourRecorder()
    recorder.observe_decision(utc(2026, 10, 25, 0, 30), OSLO, states(Boiler=True))
    recorder.observe_decision(utc(2026, 10, 25, 1, 30), OSLO, states(Boiler=False))
    recorder.flush(store, utc(2026, 10, 25, 3), OSLO)
    assert [(r.start, r.on_share) for r in store.appliance_hours()] == [
        (utc(2026, 10, 25, 0), 1.0),
        (utc(2026, 10, 25, 1), 0.0),
    ]


class FakeClient:
    def __init__(self, error: bool = False) -> None:
        self.calls = 0
        self.error = error

    async def fetch_page(self, before: str | None) -> ConsumptionPage:
        self.calls += 1
        if self.error:
            raise ConsumptionUnavailableError("TIMEOUT")
        rows = [ConsumptionHour(utc(2026, 12, 7, 12), 2.0, None)]
        return ConsumptionPage(rows, has_previous=False, start_cursor=None)


SETTINGS: dict[str, Any] = {"Settings": {"Timezone": "Europe/Oslo"}}
START = utc(2026, 12, 7, 13, 0)


def tibber(power: int, seconds_ago: float, now: datetime) -> SimpleNamespace:
    local_naive = now.astimezone().replace(tzinfo=None)
    return SimpleNamespace(
        power_reading=power,
        subscription_status=True,
        last_reading_at=local_naive - timedelta(seconds=seconds_ago),
    )


@pytest.mark.asyncio
async def test_tick_samples_fresh_power_only(store: HistoryStore) -> None:
    runner = HistoryRunner(store, FakeClient(), started_at=START)
    now = START + timedelta(minutes=1)
    await runner.tick(now, SETTINGS, tibber(4000, 5, now))
    await runner.tick(now, SETTINGS, tibber(9000, 600, now))  # stale: ignored
    await runner.tick(now, SETTINGS, None)
    await runner.tick(START + timedelta(hours=1, minutes=1), SETTINGS, None)
    assert store.realtime_hours() == [RealtimeHour(START, 4000.0, 4000.0, 1)]


@pytest.mark.asyncio
async def test_consumption_sync_waits_after_startup_then_runs_daily(
    store: HistoryStore,
) -> None:
    client = FakeClient()
    runner = HistoryRunner(store, client, started_at=START)
    await runner.tick(START + timedelta(seconds=10), SETTINGS, None)
    assert client.calls == 0  # startup delay
    await runner.tick(START + timedelta(minutes=2), SETTINGS, None)
    assert client.calls == 1
    await runner.tick(START + timedelta(hours=12), SETTINGS, None)
    assert client.calls == 1
    await runner.tick(START + timedelta(hours=25), SETTINGS, None)
    assert client.calls == 2


@pytest.mark.asyncio
async def test_failed_sync_retries_after_an_hour(store: HistoryStore) -> None:
    client = FakeClient(error=True)
    runner = HistoryRunner(store, client, started_at=START)
    await runner.tick(START + timedelta(minutes=2), SETTINGS, None)
    await runner.tick(START + timedelta(minutes=30), SETTINGS, None)
    assert client.calls == 1
    await runner.tick(START + timedelta(minutes=63), SETTINGS, None)
    assert client.calls == 2


@pytest.mark.asyncio
async def test_recording_off_calls_nothing_and_writes_nothing(
    tmp_path: Path,
) -> None:
    path = tmp_path / "history.sqlite3"
    store = HistoryStore(str(path))
    client = FakeClient()
    off = {"Settings": {"Timezone": "Europe/Oslo", "HistoryRecording": False}}
    runner = HistoryRunner(store, client, started_at=START)
    runner.recorder.observe_decision(START, OSLO, states(Boiler=True))
    now = START + timedelta(hours=2)
    await runner.tick(now, off, tibber(4000, 1, now))
    assert client.calls == 0
    assert not path.exists()
    # Decisions made while off are dropped, not written later.
    await runner.tick(now, SETTINGS, None)
    assert store.appliance_hours() == []


@pytest.mark.asyncio
async def test_retention_applies_even_when_tibber_sync_fails(
    store: HistoryStore,
) -> None:
    old = utc(2024, 1, 1)
    store.merge_appliance_hours([ApplianceHour(old, "Boiler", 1.0, 1, 1.5)])
    store.merge_realtime_hours([RealtimeHour(old, 1.0, 1.0, 1)])
    runner = HistoryRunner(store, FakeClient(error=True), started_at=START)
    await runner.tick(START + timedelta(minutes=2), SETTINGS, None)
    assert store.appliance_hours() == []
    assert store.realtime_hours() == []
