"""Hourly whole-home consumption from the Tibber GraphQL API (PDS-039).

pytibber's `get_historic_data` drops the page cursor, so this module sends its
own `consumption(resolution: HOURLY, last: 744, before: <cursor>)` query
through the GraphQL client the price fetch uses, with the stored token. Pages
come newest first; `sync_consumption` walks back until it overlaps hours
already stored (a daily refresh, or the gap after an outage), reaches the
retention limit (first-run backfill), runs out of pages, or hits `max_pages`.

Each page is upserted as it arrives, so a failure part-way keeps what was
fetched; the next sync repeats the overlap harmlessly. Hours Tibber has no
value for (`consumption: null`) are skipped, never stored as 0.

Never log or raise the token: errors carry only Tibber's error codes.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from loguru import logger

from price_driven_switch.backend.history_store import (
    ConsumptionHour,
    HistoryStore,
    hour_key,
    retention_cutoff,
)
from price_driven_switch.backend.tibber_connection import TibberConnection

PAGE_HOURS = 744  # 31 days
MAX_PAGES = 24  # about two years, a bound on one sync
LAST_SYNC_KEY = "last_consumption_sync"

CONSUMPTION_QUERY = """
query HourlyConsumption($last: Int!, $before: String) {
  viewer {
    homes {
      consumption(resolution: HOURLY, last: $last, before: $before) {
        pageInfo { hasPreviousPage startCursor }
        nodes { from consumption cost }
      }
    }
  }
}
"""


class ConsumptionUnavailableError(Exception):
    """Tibber returned errors or no usable response (message: error codes)."""


@dataclass(frozen=True)
class ConsumptionPage:
    rows: list[ConsumptionHour]
    has_previous: bool
    start_cursor: str | None


class PageSource(Protocol):
    async def fetch_page(self, before: str | None) -> ConsumptionPage: ...


def parse_nodes(nodes: list[dict[str, Any]]) -> list[ConsumptionHour]:
    """Rows keyed by the UTC start instant; hours without a value skipped."""
    rows = []
    for node in nodes:
        kwh = node.get("consumption")
        if kwh is None or node.get("from") is None:
            continue
        start = datetime.fromisoformat(node["from"]).astimezone(UTC)
        cost = node.get("cost")
        rows.append(
            ConsumptionHour(start, float(kwh), None if cost is None else float(cost))
        )
    return rows


class ConsumptionClient:
    """One page of the first home's hourly consumption."""

    def __init__(self, tibber: TibberConnection | None = None) -> None:
        self.tibber = tibber or TibberConnection()

    async def fetch_page(self, before: str | None) -> ConsumptionPage:
        response = await self.tibber.connection.execute_async(
            CONSUMPTION_QUERY,
            variables={"last": PAGE_HOURS, "before": before},
            headers={"Authorization": self.tibber.api_token},
        )
        if not isinstance(response, dict):
            raise ConsumptionUnavailableError("no response")
        if response.get("errors"):
            codes = sorted(
                {
                    str((error.get("extensions") or {}).get("code", "UNKNOWN"))
                    for error in response["errors"]
                }
            )
            raise ConsumptionUnavailableError(", ".join(codes))
        homes = ((response.get("data") or {}).get("viewer") or {}).get("homes") or []
        connection = (homes[0] or {}).get("consumption") if homes else None
        if not connection:
            return ConsumptionPage(rows=[], has_previous=False, start_cursor=None)
        info = connection.get("pageInfo") or {}
        return ConsumptionPage(
            rows=parse_nodes(connection.get("nodes") or []),
            has_previous=bool(info.get("hasPreviousPage")),
            start_cursor=info.get("startCursor"),
        )


async def sync_consumption(
    store: HistoryStore,
    client: PageSource,
    now: datetime,
    retention_months: int,
    max_pages: int = MAX_PAGES,
) -> int:
    """Backfill or refresh hourly consumption; the number of hours stored."""
    cutoff = retention_cutoff(now, retention_months)
    latest = store.latest_consumption_start()
    stop_at = latest if latest is not None else cutoff
    before: str | None = None
    stored = 0
    for _ in range(max_pages):
        page = await client.fetch_page(before)
        rows = [row for row in page.rows if row.start >= cutoff]
        stored += store.upsert_consumption(rows)
        if not page.rows or not page.has_previous or not page.start_cursor:
            break
        if min(row.start for row in page.rows) <= stop_at:
            break
        before = page.start_cursor
    store.prune(cutoff)
    store.set_meta(LAST_SYNC_KEY, hour_key(now))
    logger.info(f"[HISTORY] consumption sync stored {stored} hours")
    return stored
