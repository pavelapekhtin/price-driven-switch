"""Recording into the consumption history (PDS-039).

`HourRecorder` collects, in memory, what happens within the current hour:

- every switch decision (after overrides and power limiting), counted per
  appliance as on/off, with the appliance's nominal kW;
- realtime power samples (W), kept as max, sum and count.

`flush` writes the hours that are over to the store (`include_current` also
writes the running hour, on shutdown). Rows merge by count in the store, so a
restart within an hour adds to the same row instead of replacing it.

`HistoryRunner.tick` is the background job's step, run every few seconds by
the API lifespan: it samples the realtime reading when it is fresh (stale
readings after a websocket drop are not recorded, the gap stays a gap), flushes
finished hours, and once a day prunes rows past the retention limit and runs
the Tibber consumption sync (first one a minute after startup; a failed sync
retries after an hour). With
`Settings.HistoryRecording` off it drops what was collected and does nothing
else: no file writes, no Tibber calls.
"""

import asyncio
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import pandas as pd
from loguru import logger

from price_driven_switch.backend.consumption import (
    LAST_SYNC_KEY,
    ConsumptionUnavailableError,
    PageSource,
    sync_consumption,
)
from price_driven_switch.backend.day_hours import settings_timezone
from price_driven_switch.backend.history_store import (
    ApplianceHour,
    HistoryStore,
    RealtimeHour,
    hour_start,
    parse_key,
    retention_cutoff,
)

DEFAULT_RETENTION_MONTHS = 13
TICK_SECONDS = 10
STARTUP_DELAY = timedelta(minutes=1)
SYNC_EVERY = timedelta(hours=24)
RETRY_AFTER = timedelta(hours=1)
FRESH_READING = timedelta(seconds=60)


def history_settings(settings: dict[str, Any]) -> tuple[bool, int]:
    """(recording on, retention in months) from settings.toml, with defaults."""
    section = settings.get("Settings") or {}
    recording = bool(section.get("HistoryRecording", True))
    months = int(section.get("HistoryRetentionMonths", DEFAULT_RETENTION_MONTHS))
    return recording, months


@dataclass
class _Decisions:
    on: int = 0
    count: int = 0
    power_kw: float = 0.0


@dataclass
class _Power:
    max_w: float = 0.0
    sum_w: float = 0.0
    count: int = 0


@dataclass
class HourRecorder:
    decisions: dict[tuple[datetime, str], _Decisions] = field(
        default_factory=lambda: defaultdict(_Decisions)
    )
    power: dict[datetime, _Power] = field(default_factory=lambda: defaultdict(_Power))
    lock: threading.Lock = field(default_factory=threading.Lock)

    def observe_decision(
        self, now: datetime, tz: ZoneInfo, states: pd.DataFrame
    ) -> None:
        start = hour_start(now, tz)
        with self.lock:
            for name, row in states.iterrows():
                entry = self.decisions[(start, str(name))]
                entry.on += 1 if bool(row["on"]) else 0
                entry.count += 1
                entry.power_kw = float(row["Power"])

    def observe_power(self, now: datetime, tz: ZoneInfo, watts: float) -> None:
        start = hour_start(now, tz)
        with self.lock:
            entry = self.power[start]
            entry.max_w = max(entry.max_w, float(watts))
            entry.sum_w += float(watts)
            entry.count += 1

    def mean_kw(self, start: datetime) -> float | None:
        """Mean realtime power of the hour starting at `start` so far, kW.

        Only hours not flushed yet (the running hour) are held here.
        """
        with self.lock:
            entry = self.power.get(start)
            if entry is None or entry.count == 0:
                return None
            return entry.sum_w / entry.count / 1000

    def clear(self) -> None:
        with self.lock:
            self.decisions.clear()
            self.power.clear()

    def flush(
        self,
        store: HistoryStore,
        now: datetime,
        tz: ZoneInfo,
        include_current: bool = False,
    ) -> None:
        current = hour_start(now, tz)

        def done(start: datetime) -> bool:
            return include_current or start < current

        with self.lock:
            decisions = {k: v for k, v in self.decisions.items() if done(k[0])}
            power = {k: v for k, v in self.power.items() if done(k)}
            for key in decisions:
                del self.decisions[key]
            for key in power:
                del self.power[key]
        if not decisions and not power:
            return
        store.merge_appliance_hours(
            ApplianceHour(start, name, d.on / d.count, d.count, d.power_kw)
            for (start, name), d in sorted(decisions.items())
        )
        store.merge_realtime_hours(
            RealtimeHour(start, p.max_w, p.sum_w / p.count, p.count)
            for start, p in sorted(power.items())
        )


class PowerSource(Protocol):
    power_reading: int
    subscription_status: bool
    last_reading_at: datetime | None


def _fresh(tibber: PowerSource | None, now: datetime) -> bool:
    if tibber is None or not tibber.subscription_status:
        return False
    if tibber.last_reading_at is None:
        return False
    # last_reading_at is naive local time (datetime.now()).
    local_now = now.astimezone().replace(tzinfo=None)
    return local_now - tibber.last_reading_at < FRESH_READING


class HistoryRunner:
    def __init__(
        self,
        store: HistoryStore,
        client: PageSource,
        started_at: datetime,
        recorder: HourRecorder | None = None,
    ) -> None:
        self.store = store
        self.client = client
        self.recorder = recorder or HourRecorder()
        self.next_attempt = started_at + STARTUP_DELAY

    def _sync_due(self, now: datetime) -> bool:
        if now < self.next_attempt:
            return False
        last = self.store.get_meta(LAST_SYNC_KEY)
        return last is None or now - parse_key(last) >= SYNC_EVERY

    async def tick(
        self, now: datetime, settings: dict[str, Any], tibber: PowerSource | None
    ) -> None:
        recording, months = history_settings(settings)
        if not recording:
            self.recorder.clear()
            return
        tz = settings_timezone(settings)
        if _fresh(tibber, now):
            self.recorder.observe_power(now, tz, tibber.power_reading)  # type: ignore[union-attr]
        await asyncio.to_thread(self.recorder.flush, self.store, now, tz)
        if self._sync_due(now):
            self.next_attempt = now + RETRY_AFTER
            # Retention holds for recorded rows even without Tibber history.
            await asyncio.to_thread(self.store.prune, retention_cutoff(now, months))
            try:
                await sync_consumption(self.store, self.client, now, months)
                self.next_attempt = now + SYNC_EVERY
            except ConsumptionUnavailableError as error:
                logger.warning(f"[HISTORY] consumption sync failed: {error}")
            except Exception as error:  # network errors etc.; never the token
                logger.warning(
                    f"[HISTORY] consumption sync failed: {type(error).__name__}"
                )

    def flush_all(self, settings: dict[str, Any]) -> None:
        """Write the running hour too (shutdown)."""
        recording, _ = history_settings(settings)
        if recording:
            self.recorder.flush(
                self.store,
                datetime.now(UTC),
                settings_timezone(settings),
                include_current=True,
            )


def utc_now() -> datetime:
    return datetime.now(UTC)
