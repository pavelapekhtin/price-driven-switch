"""Read-only /api/ui/capacity endpoint (PDS-050).

Boundaries mocked: the settings file (temporary working directory), the
history store (temporary SQLite file, from the autouse `history_offline`
fixture), the clock (`capacity_services.now`). Nothing calls Tibber.
"""

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

import price_driven_switch.__main__ as main_module
from price_driven_switch.api import capacity_services, ui_services
from price_driven_switch.backend.history_store import ConsumptionHour, HistoryStore
from price_driven_switch.backend.price_file import PriceFile
from price_driven_switch.backend.switch_logic import plan_appliances

pytestmark = pytest.mark.integration

OSLO = ZoneInfo("Europe/Oslo")
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
SECRET = "secret-token-value-that-must-never-leak"


def local(*args: int) -> datetime:
    return datetime(*args, tzinfo=OSLO).astimezone(UTC)


@pytest.fixture
def client(settings_cwd: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("TIBBER_TOKEN", SECRET)
    monkeypatch.setattr(capacity_services, "now", lambda: NOW)
    monkeypatch.setattr(main_module.app.state, "pds", None, raising=False)
    # No `with`: the lifespan (Tibber, history task) does not run.
    return TestClient(main_module.app)


def test_capacity_of_an_empty_store(client: TestClient) -> None:
    response = client.get("/api/ui/capacity")
    assert response.status_code == 200, response.text
    assert SECRET not in response.text
    body = response.json()
    assert body["month"] == "2026-12"
    assert body["protect"] is False
    assert body["peaks"] == []
    assert body["step"] is None
    assert body["tariff_valid_from"] == "2026-01-01"


def test_capacity_with_history(client: TestClient) -> None:
    HistoryStore().upsert_consumption(
        [
            ConsumptionHour(local(2026, 12, 1, 18), 9.1, None),
            ConsumptionHour(local(2026, 12, 2, 18), 9.0, None),
            ConsumptionHour(local(2026, 12, 3, 18), 8.9, None),
        ]
    )
    body = client.get("/api/ui/capacity").json()
    assert body["peaks"][0] == {
        "day": "2026-12-01",
        "start": "2026-12-01T18:00:00+01:00",
        "kw": 9.1,
        "live": False,
    }
    assert body["average_kw"] == pytest.approx(9.0)
    assert body["complete"] is True
    assert body["step"] == {
        "index": 3,
        "lower_kw": 5.0,
        "upper_kw": 10.0,
        "price_per_month": 415.0,
    }
    assert body["headroom_up_kw"] == pytest.approx(1.0)
    assert body["next_step_extra_per_month"] == 185.0
    assert body["soft_cap_kw"] == 9.0


def test_schedule_gets_the_stagger_soft_cap(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        capacity_services, "current_stagger_soft_cap", lambda settings: 3.0
    )
    with (
        patch.object(PriceFile, "load_prices", AsyncMock(return_value={})),
        patch.object(ui_services, "plan_appliances", wraps=plan_appliances) as spy,
    ):
        assert client.get("/api/ui/schedule").status_code == 200
        assert spy.call_count >= 1
        assert spy.call_args_list[0].kwargs["soft_cap_kw"] == 3.0


def test_tomorrow_schedule_gets_tomorrow_cap(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Today's budget (with today's free level) must not leak into tomorrow.
    monkeypatch.setattr(
        capacity_services, "current_stagger_soft_cap", lambda settings: 3.0
    )
    monkeypatch.setattr(
        capacity_services, "current_tomorrow_stagger_soft_cap", lambda settings: 2.0
    )
    with (
        patch.object(PriceFile, "load_prices", AsyncMock(return_value={})),
        patch.object(ui_services, "plan_appliances", wraps=plan_appliances) as spy,
    ):
        assert client.get("/api/ui/schedule?day=tomorrow").status_code == 200
        caps = [call.kwargs["soft_cap_kw"] for call in spy.call_args_list]
        assert caps and all(cap == 2.0 for cap in caps)
        spy.reset_mock()
        assert client.get("/api/ui/schedule").status_code == 200
        caps = [call.kwargs["soft_cap_kw"] for call in spy.call_args_list]
        # Today's plan, then tomorrow's plan (used for the current state).
        assert caps == [3.0, 2.0]


def test_preview_for_tomorrow_gets_tomorrow_cap(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        capacity_services, "current_stagger_soft_cap", lambda settings: 3.0
    )
    monkeypatch.setattr(
        capacity_services, "current_tomorrow_stagger_soft_cap", lambda settings: 2.0
    )
    with (
        patch.object(PriceFile, "load_prices", AsyncMock(return_value={})),
        patch.object(ui_services, "plan_appliances", wraps=plan_appliances) as spy,
    ):
        for day, cap in (("tomorrow", 2.0), ("today", 3.0)):
            spy.reset_mock()
            response = client.post("/api/ui/schedule/preview", json={"day": day})
            assert response.status_code == 200, response.text
            assert spy.call_args.kwargs["soft_cap_kw"] == cap
