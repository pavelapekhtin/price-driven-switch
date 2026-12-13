"""Tibber hourly consumption backfill and refresh (PDS-039), Tibber mocked."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from python_graphql_client import GraphqlClient

from price_driven_switch.backend.consumption import (
    CONSUMPTION_QUERY,
    ConsumptionClient,
    ConsumptionPage,
    ConsumptionUnavailableError,
    parse_nodes,
    sync_consumption,
)
from price_driven_switch.backend.history_store import (
    ConsumptionHour,
    HistoryStore,
)
from price_driven_switch.backend.tibber_connection import TibberConnection

pytestmark = pytest.mark.unit

SECRET = "secret-token-value-that-must-never-leak"
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)


def node(start: datetime, kwh: float | None, cost: float | None = 1.0) -> dict:
    # Tibber sends local time with its offset.
    return {
        "from": start.astimezone().isoformat(),
        "consumption": kwh,
        "cost": cost,
    }


def response(nodes: list[dict], previous: bool, cursor: str | None) -> dict:
    return {
        "data": {
            "viewer": {
                "homes": [
                    {
                        "consumption": {
                            "pageInfo": {
                                "hasPreviousPage": previous,
                                "startCursor": cursor,
                            },
                            "nodes": nodes,
                        }
                    }
                ]
            }
        }
    }


def test_parse_nodes_keys_by_utc_and_skips_missing_hours() -> None:
    nodes = [
        {"from": "2026-10-25T02:00:00.000+02:00", "consumption": 1.0, "cost": 2.0},
        {"from": "2026-10-25T02:00:00.000+01:00", "consumption": 1.5, "cost": None},
        {"from": "2026-10-25T03:00:00.000+01:00", "consumption": None, "cost": None},
    ]
    assert parse_nodes(nodes) == [
        ConsumptionHour(datetime(2026, 10, 25, 0, tzinfo=UTC), 1.0, 2.0),
        ConsumptionHour(datetime(2026, 10, 25, 1, tzinfo=UTC), 1.5, None),
    ]


@pytest.mark.asyncio
async def test_fetch_page_sends_the_paged_query_with_the_token() -> None:
    page = response([node(NOW, 1.0)], previous=True, cursor="abc")
    with patch.object(
        GraphqlClient, "execute_async", new_callable=AsyncMock, return_value=page
    ) as execute:
        got = await ConsumptionClient(TibberConnection(SECRET)).fetch_page("xyz")
    execute.assert_awaited_once()
    args, kwargs = execute.call_args
    assert CONSUMPTION_QUERY in args
    assert kwargs["variables"] == {"last": 744, "before": "xyz"}
    assert kwargs["headers"] == {"Authorization": SECRET}
    assert got.has_previous and got.start_cursor == "abc"
    assert got.rows == [ConsumptionHour(NOW, 1.0, 1.0)]


@pytest.mark.asyncio
async def test_fetch_page_errors_do_not_carry_the_token() -> None:
    failing = {
        "errors": [{"message": "nope", "extensions": {"code": "UNAUTHENTICATED"}}]
    }
    with (
        patch.object(
            GraphqlClient, "execute_async", new_callable=AsyncMock, return_value=failing
        ),
        pytest.raises(ConsumptionUnavailableError) as error,
    ):
        await ConsumptionClient(TibberConnection(SECRET)).fetch_page(None)
    assert "UNAUTHENTICATED" in str(error.value)
    assert SECRET not in str(error.value)


@pytest.mark.asyncio
async def test_fetch_page_without_consumption_data_is_empty() -> None:
    empty = {"data": {"viewer": {"homes": [{"consumption": None}]}}}
    with patch.object(
        GraphqlClient, "execute_async", new_callable=AsyncMock, return_value=empty
    ):
        got = await ConsumptionClient(TibberConnection(SECRET)).fetch_page(None)
    assert got == ConsumptionPage(rows=[], has_previous=False, start_cursor=None)


class FakeClient:
    """Pages served newest first, as Tibber's `last`/`before` paging does."""

    def __init__(self, pages: list[ConsumptionPage]) -> None:
        self.pages = pages
        self.calls: list[str | None] = []

    async def fetch_page(self, before: str | None) -> ConsumptionPage:
        self.calls.append(before)
        return self.pages[len(self.calls) - 1]


def hours(first: datetime, count: int) -> list[ConsumptionHour]:
    return [
        ConsumptionHour(first + timedelta(hours=i), 1.0, None) for i in range(count)
    ]


@pytest.fixture
def store(tmp_path: Path) -> HistoryStore:
    return HistoryStore(str(tmp_path / "history.sqlite3"))


@pytest.mark.asyncio
async def test_backfill_pages_back_until_tibber_has_no_more(
    store: HistoryStore,
) -> None:
    newest = hours(NOW - timedelta(hours=10), 10)
    older = hours(NOW - timedelta(hours=20), 10)
    client = FakeClient(
        [
            ConsumptionPage(newest, has_previous=True, start_cursor="c1"),
            ConsumptionPage(older, has_previous=False, start_cursor="c0"),
        ]
    )
    stored = await sync_consumption(store, client, NOW, retention_months=13)
    assert client.calls == [None, "c1"]
    assert stored == 20
    assert len(store.consumption()) == 20
    assert store.get_meta("last_consumption_sync") == "2026-12-13T10:00:00Z"


@pytest.mark.asyncio
async def test_backfill_stops_at_the_retention_limit(store: HistoryStore) -> None:
    ancient = hours(datetime(2024, 1, 1, tzinfo=UTC), 5)
    recent = hours(NOW - timedelta(hours=5), 5)
    client = FakeClient(
        [
            ConsumptionPage(recent, has_previous=True, start_cursor="c1"),
            ConsumptionPage(ancient, has_previous=True, start_cursor="c0"),
            ConsumptionPage([], has_previous=False, start_cursor=None),
        ]
    )
    await sync_consumption(store, client, NOW, retention_months=13)
    # The second page is past the cutoff: its rows are dropped and paging stops.
    assert client.calls == [None, "c1"]
    assert store.consumption() == recent


@pytest.mark.asyncio
async def test_refresh_stops_once_it_overlaps_stored_hours(store: HistoryStore) -> None:
    store.upsert_consumption(hours(NOW - timedelta(hours=48), 24))
    newest = hours(NOW - timedelta(hours=30), 30)  # overlaps the stored day
    client = FakeClient([ConsumptionPage(newest, has_previous=True, start_cursor="c")])
    await sync_consumption(store, client, NOW, retention_months=13)
    assert client.calls == [None]
    assert len(store.consumption()) == 48


@pytest.mark.asyncio
async def test_refresh_after_a_long_outage_fills_the_gap(store: HistoryStore) -> None:
    store.upsert_consumption(hours(NOW - timedelta(days=60), 1))
    client = FakeClient(
        [
            ConsumptionPage(hours(NOW - timedelta(days=30), 720), True, "c1"),
            ConsumptionPage(hours(NOW - timedelta(days=60), 720), True, "c0"),
        ]
    )
    await sync_consumption(store, client, NOW, retention_months=13)
    assert client.calls == [None, "c1"]
    assert len(store.consumption()) == 1440


@pytest.mark.asyncio
async def test_sync_is_bounded_by_a_page_limit(store: HistoryStore) -> None:
    pages = [
        ConsumptionPage(hours(NOW - timedelta(hours=i + 1), 1), True, f"c{i}")
        for i in range(100)
    ]
    client = FakeClient(pages)
    await sync_consumption(store, client, NOW, retention_months=13, max_pages=5)
    assert len(client.calls) == 5


@pytest.mark.asyncio
async def test_sync_prunes_rows_past_retention(store: HistoryStore) -> None:
    store.upsert_consumption(hours(datetime(2020, 1, 1, tzinfo=UTC), 3))
    client = FakeClient(
        [ConsumptionPage(hours(NOW - timedelta(hours=2), 2), False, None)]
    )
    await sync_consumption(store, client, NOW, retention_months=13)
    assert len(store.consumption()) == 2


@pytest.mark.asyncio
async def test_a_failing_page_keeps_what_was_already_stored(
    store: HistoryStore,
) -> None:
    class Failing(FakeClient):
        async def fetch_page(self, before: str | None) -> ConsumptionPage:
            if before is not None:
                raise ConsumptionUnavailableError("TIMEOUT")
            return await super().fetch_page(before)

    client = Failing([ConsumptionPage(hours(NOW - timedelta(hours=3), 3), True, "c")])
    with pytest.raises(ConsumptionUnavailableError):
        await sync_consumption(store, client, NOW, retention_months=13)
    assert len(store.consumption()) == 3
    assert store.get_meta("last_consumption_sync") is None
