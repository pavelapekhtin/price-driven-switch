"""Read-only consumption history endpoints under /api/ui/history (PDS-039).

Boundaries mocked: the settings file (temporary working directory), the
history store (temporary SQLite file, from the autouse `history_offline`
fixture), the clock (`history_services.now`) and the Tibber realtime
subscription. Nothing calls Tibber.
"""

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, PropertyMock, patch
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

import price_driven_switch.__main__ as main_module
from price_driven_switch.api import history_services
from price_driven_switch.backend.history_store import (
    ApplianceHour,
    ConsumptionHour,
    HistoryStore,
    RealtimeHour,
)
from price_driven_switch.backend.price_file import PriceFile
from price_driven_switch.backend.prices import Prices
from price_driven_switch.backend.tibber_connection import TibberRealtimeConnection

pytestmark = pytest.mark.integration

OSLO = ZoneInfo("Europe/Oslo")
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
SECRET = "secret-token-value-that-must-never-leak"


def local(*args: int) -> datetime:
    return datetime(*args, tzinfo=OSLO).astimezone(UTC)


@pytest.fixture
def store(settings_cwd: Path, monkeypatch: pytest.MonkeyPatch) -> HistoryStore:
    monkeypatch.setenv("TIBBER_TOKEN", SECRET)
    monkeypatch.setattr(history_services, "now", lambda: NOW)
    return HistoryStore()


@pytest.fixture
def client(store: HistoryStore) -> TestClient:
    # No `with`: the lifespan (Tibber, history task) does not run.
    return TestClient(main_module.app)


def get_json(client: TestClient, url: str) -> Any:
    response = client.get(url)
    assert response.status_code == 200, response.text
    assert SECRET not in response.text
    return response.json()


def seed(store: HistoryStore) -> None:
    mon_1, mon_2 = local(2026, 11, 30, 14), local(2026, 12, 7, 14)
    store.upsert_consumption(
        [
            ConsumptionHour(mon_1, 2.0, 1.0),
            ConsumptionHour(mon_2, 4.0, 2.0),
            ConsumptionHour(local(2025, 1, 6, 14), 9.0, None),  # outside 90 days
        ]
    )
    store.merge_appliance_hours(
        [
            ApplianceHour(mon_1, "Boiler 1", 1.0, 6, 1.5),
            ApplianceHour(mon_2, "Boiler 1", 0.0, 6, 1.5),
        ]
    )
    store.merge_realtime_hours([RealtimeHour(mon_2, 7300.0, 4000.0, 360)])
    store.set_meta("last_consumption_sync", "2026-12-13T06:00:00Z")


def test_status_of_an_empty_store(client: TestClient) -> None:
    assert get_json(client, "/api/ui/history/status") == {
        "recording": True,
        "retention_months": 13,
        "consumption_hours": 0,
        "appliance_hours": 0,
        "realtime_hours": 0,
        "first_hour": None,
        "last_hour": None,
        "last_sync_at": None,
    }


def test_status_reports_counts_and_range(
    client: TestClient, store: HistoryStore
) -> None:
    seed(store)
    body = get_json(client, "/api/ui/history/status")
    assert body["consumption_hours"] == 3
    assert body["appliance_hours"] == 2
    assert body["realtime_hours"] == 1
    assert body["first_hour"] == "2025-01-06T14:00:00+01:00"
    assert body["last_hour"] == "2026-12-07T14:00:00+01:00"
    assert body["last_sync_at"] == "2026-12-13T07:00:00+01:00"


def test_profile_of_whole_home_consumption(
    client: TestClient, store: HistoryStore
) -> None:
    seed(store)
    body = get_json(client, "/api/ui/history/profile")
    assert body["series"] == "whole"
    assert body["days"] == 90
    assert body["cells"] == [
        {
            "weekday": 0,
            "hour": 14,
            "samples": 2,
            "mean_kw": 3.0,
            "median_kw": 3.0,
            "p90_kw": pytest.approx(3.8),
            "p95_kw": pytest.approx(3.9),
            "max_kw": 4.0,
        }
    ]


def test_profile_of_the_baseline(client: TestClient, store: HistoryStore) -> None:
    seed(store)
    body = get_json(client, "/api/ui/history/profile?series=baseline")
    (cell,) = body["cells"]
    # 2.0 - 1.5 (Boiler 1 on) and 4.0 - 0 (off).
    assert (cell["samples"], cell["max_kw"]) == (2, 4.0)
    assert cell["mean_kw"] == pytest.approx(2.25)


def test_profile_window_covers_older_data_when_asked(
    client: TestClient, store: HistoryStore
) -> None:
    seed(store)
    body = get_json(client, "/api/ui/history/profile?days=730")
    assert sum(cell["samples"] for cell in body["cells"]) == 3


@pytest.mark.parametrize("query", ["series=nope", "days=0", "days=100000"])
def test_profile_rejects_bad_queries(client: TestClient, query: str) -> None:
    assert client.get(f"/api/ui/history/profile?{query}").status_code == 422


def test_monthly_peaks(client: TestClient, store: HistoryStore) -> None:
    seed(store)
    body = get_json(client, "/api/ui/history/peaks?top=3&months=36")
    assert body["months"] == [
        {
            "month": "2025-01",
            "peaks": [{"start": "2025-01-06T14:00:00+01:00", "kw": 9.0}],
            "mean_top_kw": 9.0,
            "realtime_max_kw": None,
        },
        {
            "month": "2026-11",
            "peaks": [{"start": "2026-11-30T14:00:00+01:00", "kw": 2.0}],
            "mean_top_kw": 2.0,
            "realtime_max_kw": None,
        },
        {
            "month": "2026-12",
            "peaks": [{"start": "2026-12-07T14:00:00+01:00", "kw": 4.0}],
            "mean_top_kw": 4.0,
            "realtime_max_kw": 7.3,
        },
    ]


def test_monthly_peaks_limited_to_recent_months(
    client: TestClient, store: HistoryStore
) -> None:
    seed(store)
    body = get_json(client, "/api/ui/history/peaks?months=2")
    assert [m["month"] for m in body["months"]] == ["2026-11", "2026-12"]


@pytest.fixture
def lifespan_patches(
    settings_cwd: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    # Fresh state; monkeypatch restores whatever was there afterwards.
    monkeypatch.setattr(main_module.app.state, "pds", None, raising=False)

    async def fake_subscribe(self: TibberRealtimeConnection) -> None:
        self.power_reading = 0

    with (
        patch.object(
            TibberRealtimeConnection, "subscribe_to_realtime_data", fake_subscribe
        ),
        patch.object(TibberRealtimeConnection, "close", AsyncMock()),
        patch.object(PriceFile, "load_prices", AsyncMock(return_value={})),
        patch.object(Prices, "offset_now", new_callable=PropertyMock) as offset,
    ):
        offset.return_value = 0.4
        yield


def test_decisions_reach_the_store_on_shutdown(lifespan_patches: None) -> None:
    with TestClient(main_module.app) as test_client:
        assert test_client.get("/api/").status_code == 200
    # The running hour is written when the app stops.
    rows = HistoryStore().appliance_hours()
    assert {row.appliance for row in rows} == {"Boiler 1", "Boiler 2", "Floor"}
    assert all(row.decisions == 1 for row in rows)
