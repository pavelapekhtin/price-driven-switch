"""Consumption history in `config/history.sqlite3` (PDS-039).

The file sits in the config volume next to settings.toml, so it survives
container restarts and image updates; it is gitignored and never baked into the
image. Stdlib `sqlite3`, no new dependency.

Tables, all keyed by the hour's **UTC start instant** (`YYYY-MM-DDTHH:MM:SSZ`),
never the local clock hour: on the 25-hour autumn day both 02:00 hours have
their own key, and the 23-hour spring day simply has no 02:00 row.

- `consumption`: whole-home kWh per hour from Tibber (= average kW for the
  hour), upserted, so a re-fetch is idempotent and a corrected value replaces
  the old one.
- `appliance_hours`: what the app decided per appliance and hour (after
  overrides and power limiting) as the share of decisions that were "on", with
  the decision count and the appliance's nominal kW at the time. Merged by
  decision count, so a restart within the hour adds to the row.
- `realtime_hours`: max and mean of the realtime power samples per hour (W),
  merged by sample count.
- `meta`: small key/value state (last sync time).

Hours with no data simply have no row; aggregates read only what exists.
Retention: `prune(cutoff)` drops rows older than the cutoff from every table.
"""

import os
import sqlite3
import threading
from calendar import monthrange
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

PATH_HISTORY = "price_driven_switch/config/history.sqlite3"
KEY_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
ONE_HOUR = timedelta(hours=1)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS consumption (
    hour_start TEXT PRIMARY KEY,
    kwh REAL NOT NULL,
    cost REAL
);
CREATE TABLE IF NOT EXISTS appliance_hours (
    hour_start TEXT NOT NULL,
    appliance TEXT NOT NULL,
    on_share REAL NOT NULL,
    decisions INTEGER NOT NULL,
    power_kw REAL NOT NULL,
    PRIMARY KEY (hour_start, appliance)
);
CREATE TABLE IF NOT EXISTS realtime_hours (
    hour_start TEXT PRIMARY KEY,
    max_w REAL NOT NULL,
    mean_w REAL NOT NULL,
    samples INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

_lock = threading.Lock()


@dataclass(frozen=True)
class ConsumptionHour:
    start: datetime  # aware, UTC
    kwh: float
    cost: float | None


@dataclass(frozen=True)
class ApplianceHour:
    start: datetime
    appliance: str
    on_share: float
    decisions: int
    power_kw: float


@dataclass(frozen=True)
class RealtimeHour:
    start: datetime
    max_w: float
    mean_w: float
    samples: int


def hour_key(moment: datetime) -> str:
    """The storage key of an aware instant: its UTC time, ISO with a Z."""
    if moment.tzinfo is None:
        raise ValueError("history keys need an aware datetime")
    return moment.astimezone(UTC).strftime(KEY_FORMAT)


def parse_key(key: str) -> datetime:
    return datetime.strptime(key, KEY_FORMAT).replace(tzinfo=UTC)


def hour_start(moment: datetime, tz: ZoneInfo) -> datetime:
    """Start of the local hour containing an aware `moment`, as a UTC instant."""
    local = moment.astimezone(tz)
    floored = local.replace(minute=0, second=0, microsecond=0)
    return floored.astimezone(UTC)


def local_day_hour_starts(day: date, tz: ZoneInfo) -> list[datetime]:
    """UTC start of every real hour of a local day (23, 24 or 25)."""
    start = datetime.combine(day, time(), tzinfo=tz).astimezone(UTC)
    end = datetime.combine(day + timedelta(days=1), time(), tzinfo=tz)
    count = int((end.astimezone(UTC) - start) // ONE_HOUR)
    return [start + index * ONE_HOUR for index in range(count)]


def retention_cutoff(now: datetime, months: int) -> datetime:
    """`now` minus whole calendar months (day clamped to the month's end)."""
    total = now.year * 12 + (now.month - 1) - months
    year, month = divmod(total, 12)
    month += 1
    day = min(now.day, monthrange(year, month)[1])
    return now.replace(year=year, month=month, day=day)


class HistoryStore:
    def __init__(self, path: str | None = None) -> None:
        self.path = path or PATH_HISTORY

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with _lock:
            connection = sqlite3.connect(self.path)
            try:
                connection.executescript(_SCHEMA)
                with connection:
                    yield connection
            finally:
                connection.close()

    def _read(self, query: str, params: tuple = ()) -> list[tuple]:
        """Rows of a query; a missing file reads as empty and is not created."""
        if not os.path.exists(self.path):
            return []
        with self._connect() as connection:
            return connection.execute(query, params).fetchall()

    @staticmethod
    def _range(since: datetime | None, until: datetime | None) -> tuple[str, tuple]:
        clauses, params = [], []
        if since is not None:
            clauses.append("hour_start >= ?")
            params.append(hour_key(since))
        if until is not None:
            clauses.append("hour_start < ?")
            params.append(hour_key(until))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        return where, tuple(params)

    # Consumption

    def upsert_consumption(self, rows: Iterable[ConsumptionHour]) -> int:
        data = [(hour_key(r.start), r.kwh, r.cost) for r in rows]
        if not data:
            return 0
        with self._connect() as connection:
            connection.executemany(
                "INSERT INTO consumption (hour_start, kwh, cost) VALUES (?, ?, ?)"
                " ON CONFLICT(hour_start) DO UPDATE SET"
                " kwh = excluded.kwh, cost = excluded.cost",
                data,
            )
        return len(data)

    def consumption(
        self, since: datetime | None = None, until: datetime | None = None
    ) -> list[ConsumptionHour]:
        where, params = self._range(since, until)
        rows = self._read(
            f"SELECT hour_start, kwh, cost FROM consumption{where} ORDER BY hour_start",
            params,
        )
        return [ConsumptionHour(parse_key(k), kwh, cost) for k, kwh, cost in rows]

    def latest_consumption_start(self) -> datetime | None:
        rows = self._read("SELECT MAX(hour_start) FROM consumption")
        return parse_key(rows[0][0]) if rows and rows[0][0] else None

    # Appliance decisions

    def merge_appliance_hours(self, rows: Iterable[ApplianceHour]) -> None:
        data = [
            (hour_key(r.start), r.appliance, r.on_share, r.decisions, r.power_kw)
            for r in rows
        ]
        if not data:
            return
        with self._connect() as connection:
            connection.executemany(
                "INSERT INTO appliance_hours"
                " (hour_start, appliance, on_share, decisions, power_kw)"
                " VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT(hour_start, appliance) DO UPDATE SET"
                " on_share = (on_share * decisions"
                " + excluded.on_share * excluded.decisions)"
                " / (decisions + excluded.decisions),"
                " decisions = decisions + excluded.decisions,"
                " power_kw = excluded.power_kw",
                data,
            )

    def appliance_hours(
        self, since: datetime | None = None, until: datetime | None = None
    ) -> list[ApplianceHour]:
        where, params = self._range(since, until)
        rows = self._read(
            "SELECT hour_start, appliance, on_share, decisions, power_kw"
            f" FROM appliance_hours{where} ORDER BY hour_start, appliance",
            params,
        )
        return [ApplianceHour(parse_key(k), *rest) for k, *rest in rows]

    # Realtime summaries

    def merge_realtime_hours(self, rows: Iterable[RealtimeHour]) -> None:
        data = [(hour_key(r.start), r.max_w, r.mean_w, r.samples) for r in rows]
        if not data:
            return
        with self._connect() as connection:
            connection.executemany(
                "INSERT INTO realtime_hours (hour_start, max_w, mean_w, samples)"
                " VALUES (?, ?, ?, ?)"
                " ON CONFLICT(hour_start) DO UPDATE SET"
                " max_w = MAX(max_w, excluded.max_w),"
                " mean_w = (mean_w * samples + excluded.mean_w * excluded.samples)"
                " / (samples + excluded.samples),"
                " samples = samples + excluded.samples",
                data,
            )

    def realtime_hours(
        self, since: datetime | None = None, until: datetime | None = None
    ) -> list[RealtimeHour]:
        where, params = self._range(since, until)
        rows = self._read(
            "SELECT hour_start, max_w, mean_w, samples"
            f" FROM realtime_hours{where} ORDER BY hour_start",
            params,
        )
        return [RealtimeHour(parse_key(k), *rest) for k, *rest in rows]

    # Housekeeping

    def prune(self, cutoff: datetime) -> None:
        """Drop every row whose hour starts before `cutoff`."""
        if not os.path.exists(self.path):
            return
        key = hour_key(cutoff)
        with self._connect() as connection:
            for table in ("consumption", "appliance_hours", "realtime_hours"):
                connection.execute(f"DELETE FROM {table} WHERE hour_start < ?", (key,))

    def get_meta(self, key: str) -> str | None:
        rows = self._read("SELECT value FROM meta WHERE key = ?", (key,))
        return rows[0][0] if rows else None

    def set_meta(self, key: str, value: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def counts(self) -> dict[str, int]:
        tables = {
            "consumption": "consumption",
            "appliance": "appliance_hours",
            "realtime": "realtime_hours",
        }
        result = {}
        for name, table in tables.items():
            rows = self._read(f"SELECT COUNT(*) FROM {table}")
            result[name] = rows[0][0] if rows else 0
        return result
