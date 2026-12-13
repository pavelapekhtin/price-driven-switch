"""The /api/ui/ HTTP API used by the new frontend (PDS-055).

Boundaries mocked: the settings file (temporary working directory), the price
cache (`PriceFile.load_prices` / `PriceFile.cached`), the Tibber realtime
subscription, token checks (`TibberConnection.check_token_validity`) and the
clock (`ui_services.now`).

Fixture day: Monday 2026-12-07, 14:10. Spot today rises 0.50 + h/100 NOK. The
grid-rent period from 2026-01-01 has night 20-08 at 30 øre and day at 60 øre,
so totals sort as hours 0-7, then 20-23, then 8-19. Boiler (Setpoint 0.5) is on
for the 12 cheapest hours (0-7 and 20-23); Floor (Setpoint 1) is on all day.
"""

from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, PropertyMock, patch

import pandas as pd
import pytest
import toml
from fastapi.testclient import TestClient
from freezegun import freeze_time

import price_driven_switch.__main__ as main_module
from price_driven_switch.api import ui_services
from price_driven_switch.backend.price_file import PriceFile
from price_driven_switch.backend.prices import Prices
from price_driven_switch.backend.tibber_connection import (
    TibberConnection,
    TibberRealtimeConnection,
)

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 7, 14, 10)
FETCHED_AT = datetime(2026, 12, 7, 0, 5)
SECRET = "secret-token-value-that-must-never-leak"

SETTINGS: dict[str, Any] = {
    "Appliances": {
        "Boiler": {"Setpoint": 0.5, "Power": 1.5, "Priority": 2},
        "Floor": {"Setpoint": 1.0, "Power": 0.8, "Priority": 1},
    },
    "Settings": {
        "MaxPower": 1.0,
        "Timezone": "Europe/Oslo",
        "IncludeGridRent": True,
        "UseNorgespris": False,
        "NorgesprisRate": 50.0,
        "GridRent": {
            "JanMar": {"Day": 50.0, "Night": 40.0},
            "AprDec": {"Day": 55.0, "Night": 45.0},
            "Periods": [
                {
                    "ValidFrom": "2026-01-01",
                    "NightStart": 20,
                    "NightEnd": 8,
                    "JanMar": {"Day": 60.0, "Night": 30.0},
                    "AprDec": {"Day": 60.0, "Night": 30.0},
                }
            ],
        },
    },
}


def api_dict(today: list[float], tomorrow: list[float]) -> dict:
    return {
        "data": {
            "viewer": {
                "homes": [
                    {
                        "currentSubscription": {
                            "priceInfo": {
                                "today": [{"total": p} for p in today],
                                "tomorrow": [{"total": p} for p in tomorrow],
                            }
                        }
                    }
                ]
            }
        }
    }


SPOT_TODAY = [0.5 + h / 100 for h in range(24)]


class FakeTibber:
    def __init__(self) -> None:
        self.instance: TibberRealtimeConnection | None = None

    def set(
        self,
        power_reading: int,
        subscription_status: bool = True,
        last_reading_at: datetime | None = None,
    ) -> None:
        assert self.instance is not None
        self.instance.power_reading = power_reading
        self.instance.subscription_status = subscription_status
        self.instance.last_reading_at = last_reading_at


class PriceCache:
    """What the patched price cache returns."""

    def __init__(self) -> None:
        self.fetched_at: datetime | None = FETCHED_AT
        self.data = api_dict(SPOT_TODAY, [])

    def cached(self) -> tuple[datetime | None, dict]:
        return self.fetched_at, self.data


@pytest.fixture
def settings_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    config_dir = tmp_path / "price_driven_switch" / "config"
    config_dir.mkdir(parents=True)
    with open(config_dir / "settings.toml", "w", encoding="utf-8") as file:
        toml.dump(SETTINGS, file)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TIBBER_TOKEN", SECRET)
    monkeypatch.setattr(ui_services, "now", lambda: NOW)
    return tmp_path


@pytest.fixture
def price_cache() -> Iterator[PriceCache]:
    cache = PriceCache()

    async def load_prices(self: PriceFile) -> dict:
        return cache.data

    def cached(self: PriceFile) -> tuple[datetime | None, dict]:
        return cache.cached()

    with (
        patch.object(PriceFile, "load_prices", load_prices),
        patch.object(PriceFile, "cached", cached),
    ):
        yield cache


@pytest.fixture
def fake_tibber(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeTibber]:
    fake = FakeTibber()

    async def fake_subscribe(self: TibberRealtimeConnection) -> None:
        fake.instance = self

    monkeypatch.setattr(main_module.app.state, "pds", None, raising=False)
    with (
        patch.object(
            TibberRealtimeConnection, "subscribe_to_realtime_data", fake_subscribe
        ),
        patch.object(TibberRealtimeConnection, "close", AsyncMock()),
    ):
        yield fake


@pytest.fixture
def client(
    settings_dir: Path, price_cache: PriceCache, fake_tibber: FakeTibber
) -> Iterator[TestClient]:
    with TestClient(main_module.app) as test_client:
        test_client.get("/")
        yield test_client


def get_json(client: TestClient, url: str) -> Any:
    response = client.get(url)
    assert response.status_code == 200, response.text
    return response.json()


def saved_settings(settings_dir: Path) -> dict:
    path = settings_dir / "price_driven_switch" / "config" / "settings.toml"
    with open(path, encoding="utf-8") as file:
        return toml.load(file)


# Prices -----------------------------------------------------------------------


def test_prices_today_split_per_hour(client: TestClient) -> None:
    body = get_json(client, "/api/ui/prices")
    assert body["day"] == "today"
    assert body["date"] == "2026-12-07"
    assert body["published"] is True
    assert body["tomorrow_published"] is False
    assert body["stale"] is False
    assert body["fetched_at"] == "2026-12-07T00:05:00"
    assert body["price_source"] == "spot"
    assert body["include_grid_rent"] is True
    assert body["norgespris_rate"] == 50.0
    assert body["night_window"] == {"start": 20, "end": 8}
    assert len(body["hours"]) == 24
    assert body["hours"][14] == {
        "hour": 14,
        "start": "2026-12-07T14:00:00",
        "energy": 64.0,
        "grid_rent": 60.0,
        "total": 124.0,
        "night": False,
        "grid_rate": "day",
    }
    assert body["hours"][21]["night"] is True
    assert body["hours"][21]["grid_rate"] == "night"
    assert body["hours"][21]["total"] == 101.0


def test_prices_without_grid_rent_total_is_energy(
    client: TestClient, settings_dir: Path
) -> None:
    client.put(
        "/api/ui/settings/price",
        json={
            "include_grid_rent": False,
            "norgespris_rate": 50.0,
            "energy_source": "spot",
        },
    )
    hour = get_json(client, "/api/ui/prices")["hours"][14]
    assert hour["grid_rent"] == 60.0
    assert hour["total"] == 64.0


def test_prices_norgespris_source(client: TestClient) -> None:
    response = client.put(
        "/api/ui/settings/price",
        json={
            "include_grid_rent": True,
            "norgespris_rate": 40.0,
            "energy_source": "norgespris",
        },
    )
    assert response.status_code == 200, response.text
    body = get_json(client, "/api/ui/prices?day=tomorrow")
    assert body["price_source"] == "norgespris"
    assert body["date"] == "2026-12-08"
    # Fixed energy price is known for tomorrow; spot is still unpublished.
    assert body["published"] is True
    assert body["tomorrow_published"] is False
    assert body["hours"][3]["energy"] == 40.0


def test_prices_tomorrow_unpublished(client: TestClient) -> None:
    body = get_json(client, "/api/ui/prices?day=tomorrow")
    assert body["published"] is False
    assert body["hours"] == []


def test_prices_stale_when_cache_is_from_an_earlier_day(
    client: TestClient, price_cache: PriceCache
) -> None:
    price_cache.fetched_at = NOW - timedelta(days=1)
    assert get_json(client, "/api/ui/prices")["stale"] is True


def test_prices_falls_back_to_cache_when_tibber_fails(
    client: TestClient, price_cache: PriceCache
) -> None:
    with patch.object(
        PriceFile, "load_prices", AsyncMock(side_effect=ConnectionError("down"))
    ):
        body = get_json(client, "/api/ui/prices")
    assert body["published"] is True
    assert body["fetched_at"] == "2026-12-07T00:05:00"


def test_prices_rejects_unknown_day(client: TestClient) -> None:
    assert client.get("/api/ui/prices?day=yesterday").status_code == 422


# Schedule ---------------------------------------------------------------------


def test_schedule_today_per_appliance_and_current_state(client: TestClient) -> None:
    body = get_json(client, "/api/ui/schedule")
    assert body["date"] == "2026-12-07"
    assert body["published"] is True
    boiler, floor = body["appliances"]
    assert boiler["name"] == "Boiler"
    assert boiler["mode"] == "price_limit"
    assert boiler["setpoint"] == 0.5
    expected = [h < 8 or h >= 20 for h in range(24)]
    assert boiler["hours"] == expected
    assert boiler["current"] == {
        "on": False,
        "price_on": False,
        "reason": "above_limit",
        "next_change": "2026-12-07T20:00:00",
    }
    assert floor["hours"] == [True] * 24
    assert floor["current"] == {
        "on": True,
        "price_on": True,
        "reason": "within_limit",
        "next_change": None,
    }


def test_schedule_cutoff_is_the_threshold_price(client: TestClient) -> None:
    boiler = get_json(client, "/api/ui/schedule")["appliances"][0]
    # Setpoint 0.5 -> position round(11.5) = 12 -> hour 8 total 0.58 + 0.60.
    assert boiler["cutoff"] == 118.0


def test_schedule_held_off_by_power_limiting(
    client: TestClient,
) -> None:
    state = client.app.state.pds  # type: ignore[attr-defined]
    state.previous_switch_states = pd.DataFrame(
        {"Setpoint": [0.5, 1.0], "Power": [1.5, 0.8], "Priority": [2, 1]}
        | {"on": [False, False]},
        index=pd.Index(["Boiler", "Floor"], name="Appliance"),
    )
    floor = get_json(client, "/api/ui/schedule")["appliances"][1]
    assert floor["current"]["on"] is False
    assert floor["current"]["price_on"] is True
    assert floor["current"]["reason"] == "held_off"


def test_schedule_next_change_looks_into_tomorrow(
    client: TestClient, price_cache: PriceCache
) -> None:
    # Spot only, falling through today: Floor (Setpoint 0.5) is on for hours
    # 12-23. Tomorrow hour 0 is the dearest hour, so Floor first turns off then.
    client.put(
        "/api/ui/settings/price",
        json={
            "include_grid_rent": False,
            "norgespris_rate": 50.0,
            "energy_source": "spot",
        },
    )
    price_cache.data = api_dict([1.0 - h / 100 for h in range(24)], [2.0] + [0.1] * 23)
    client.put(
        "/api/ui/settings/appliances/Floor",
        json={"name": "Floor", "setpoint": 0.5, "power_kw": 0.8, "priority": 1},
    )
    floor = get_json(client, "/api/ui/schedule")["appliances"][1]
    assert floor["hours"] == [h >= 12 for h in range(24)]
    assert floor["current"]["price_on"] is True
    assert floor["current"]["next_change"] == "2026-12-08T00:00:00"


def test_schedule_tomorrow_has_no_current_state(
    client: TestClient, price_cache: PriceCache
) -> None:
    price_cache.data = api_dict(SPOT_TODAY, SPOT_TODAY)
    body = get_json(client, "/api/ui/schedule?day=tomorrow")
    assert body["date"] == "2026-12-08"
    assert body["published"] is True
    assert all(a["current"] is None for a in body["appliances"])


def test_schedule_tomorrow_unpublished(client: TestClient) -> None:
    body = get_json(client, "/api/ui/schedule?day=tomorrow")
    assert body["published"] is False
    assert all(a["hours"] == [] for a in body["appliances"])


# Settings ---------------------------------------------------------------------


def test_settings_read(client: TestClient) -> None:
    body = get_json(client, "/api/ui/settings")
    assert body["appliances"] == [
        {
            "name": "Boiler",
            "mode": "price_limit",
            "setpoint": 0.5,
            "hours_per_day": None,
            "spread": 0.5,
            "power_kw": 1.5,
            "priority": 2,
        }
        | NO_LIMITS,
        {
            "name": "Floor",
            "mode": "price_limit",
            "setpoint": 1.0,
            "hours_per_day": None,
            "spread": 0.5,
            "power_kw": 0.8,
            "priority": 1,
        }
        | NO_LIMITS,
    ]
    assert body["power_limit"] == {"enabled": True, "budget_kw": 1.0}
    assert body["price"] == {
        "include_grid_rent": True,
        "norgespris_rate": 50.0,
        "energy_source": "spot",
    }
    assert body["grid_rent"] == {
        "base": {
            "jan_mar": {"day": 50.0, "night": 40.0},
            "apr_dec": {"day": 55.0, "night": 45.0},
        },
        "periods": [
            {
                "valid_from": "2026-01-01",
                "night_start": 20,
                "night_end": 8,
                "jan_mar": {"day": 60.0, "night": 30.0},
                "apr_dec": {"day": 60.0, "night": 30.0},
            }
        ],
    }
    assert body["tibber"] == {"token_configured": True}


def test_appliance_add_edit_rename_remove(
    client: TestClient, settings_dir: Path
) -> None:
    new = {"name": "Hot Tub", "setpoint": 0.25, "power_kw": 3.0, "priority": 3}
    response = client.post("/api/ui/settings/appliances", json=new)
    assert response.status_code == 201, response.text
    assert (
        response.json()
        == new
        | {
            "mode": "price_limit",
            "hours_per_day": None,
            "spread": 0.5,
        }
        | NO_LIMITS
    )
    assert saved_settings(settings_dir)["Appliances"]["Hot Tub"] == {
        "Setpoint": 0.25,
        "Power": 3.0,
        "Priority": 3,
        "Mode": "price_limit",
        "Spread": 0.5,
    }
    assert client.post("/api/ui/settings/appliances", json=new).status_code == 409

    edited = new | {"name": "Spa", "setpoint": 0.75}
    response = client.put("/api/ui/settings/appliances/Hot Tub", json=edited)
    assert response.status_code == 200, response.text
    appliances = saved_settings(settings_dir)["Appliances"]
    assert list(appliances) == ["Boiler", "Floor", "Spa"]
    assert appliances["Spa"]["Setpoint"] == 0.75

    clash = edited | {"name": "Boiler"}
    assert client.put("/api/ui/settings/appliances/Spa", json=clash).status_code == 409

    assert client.delete("/api/ui/settings/appliances/Spa").status_code == 204
    assert list(saved_settings(settings_dir)["Appliances"]) == ["Boiler", "Floor"]
    assert client.delete("/api/ui/settings/appliances/Spa").status_code == 404
    response = client.put("/api/ui/settings/appliances/Nope", json=edited)
    assert response.status_code == 404


def test_appliance_validation(client: TestClient) -> None:
    bad = {"name": "X", "setpoint": 1.5, "power_kw": 1.0, "priority": 1}
    assert client.post("/api/ui/settings/appliances", json=bad).status_code == 422
    bad = {"name": "X", "setpoint": 0.5, "power_kw": 1.0, "priority": 0}
    assert client.post("/api/ui/settings/appliances", json=bad).status_code == 422
    bad = {"name": "", "setpoint": 0.5, "power_kw": 1.0, "priority": 1}
    assert client.post("/api/ui/settings/appliances", json=bad).status_code == 422


def test_appliance_edit_keeps_unknown_keys(
    client: TestClient, settings_dir: Path
) -> None:
    path = settings_dir / "price_driven_switch" / "config" / "settings.toml"
    data = saved_settings(settings_dir)
    data["Appliances"]["Floor"]["Future"] = 7
    path.write_text(toml.dumps(data), encoding="utf-8")
    edited = {"name": "Floor", "setpoint": 0.4, "power_kw": 0.9, "priority": 1}
    assert client.put("/api/ui/settings/appliances/Floor", json=edited).is_success
    assert saved_settings(settings_dir)["Appliances"]["Floor"]["Future"] == 7


def test_power_limit_write(client: TestClient, settings_dir: Path) -> None:
    response = client.put(
        "/api/ui/settings/power-limit", json={"enabled": True, "budget_kw": 6.5}
    )
    assert response.json() == {"enabled": True, "budget_kw": 6.5}
    assert saved_settings(settings_dir)["Settings"]["MaxPower"] == 6.5

    response = client.put(
        "/api/ui/settings/power-limit", json={"enabled": False, "budget_kw": 6.5}
    )
    # MaxPower 0 is how settings.toml spells "limiting off"; the budget is kept
    # in PowerBudget so re-enabling does not need it typed again (PDS-068).
    assert response.json() == {"enabled": False, "budget_kw": 6.5}
    saved = saved_settings(settings_dir)["Settings"]
    assert saved["MaxPower"] == 0.0
    assert saved["PowerBudget"] == 6.5
    body = get_json(client, "/api/ui/settings")
    assert body["power_limit"] == {"enabled": False, "budget_kw": 6.5}

    bad = {"enabled": True, "budget_kw": 0}
    assert client.put("/api/ui/settings/power-limit", json=bad).status_code == 422


def test_power_limit_off_in_file_without_power_budget(
    client: TestClient, settings_dir: Path
) -> None:
    legacy = saved_settings(settings_dir)
    legacy["Settings"]["MaxPower"] = 0.0
    assert "PowerBudget" not in legacy["Settings"]
    path = settings_dir / "price_driven_switch" / "config" / "settings.toml"
    with open(path, "w", encoding="utf-8") as file:
        toml.dump(legacy, file)

    body = get_json(client, "/api/ui/settings")
    assert body["power_limit"] == {"enabled": False, "budget_kw": 0.0}


def test_price_settings_write(client: TestClient, settings_dir: Path) -> None:
    body = {
        "include_grid_rent": False,
        "norgespris_rate": 40.0,
        "energy_source": "norgespris",
    }
    response = client.put("/api/ui/settings/price", json=body)
    assert response.json() == body
    saved = saved_settings(settings_dir)["Settings"]
    assert saved["IncludeGridRent"] is False
    assert saved["UseNorgespris"] is True
    assert saved["NorgesprisRate"] == 40.0
    assert get_json(client, "/api/ui/settings")["price"] == body
    bad = body | {"energy_source": "stromstotte"}
    assert client.put("/api/ui/settings/price", json=bad).status_code == 422


def test_grid_rent_write_sorts_periods(client: TestClient, settings_dir: Path) -> None:
    rates = {"day": 61.0, "night": 31.0}
    body = {
        "base": {"jan_mar": rates, "apr_dec": rates},
        "periods": [
            {
                "valid_from": "2028-01-01",
                "night_start": 21,
                "night_end": 7,
                "jan_mar": rates,
                "apr_dec": rates,
            },
            {
                "valid_from": "2027-01-01",
                "night_start": 20,
                "night_end": 8,
                "jan_mar": rates,
                "apr_dec": rates,
            },
        ],
    }
    response = client.put("/api/ui/settings/grid-rent", json=body)
    assert response.status_code == 200, response.text
    assert [p["valid_from"] for p in response.json()["periods"]] == [
        "2027-01-01",
        "2028-01-01",
    ]
    grid = saved_settings(settings_dir)["Settings"]["GridRent"]
    assert grid["JanMar"] == {"Day": 61.0, "Night": 31.0}
    assert [str(p["ValidFrom"]) for p in grid["Periods"]] == [
        "2027-01-01",
        "2028-01-01",
    ]
    bad = body | {"periods": [body["periods"][0] | {"night_start": 24}]}
    assert client.put("/api/ui/settings/grid-rent", json=bad).status_code == 422


def test_token_check_and_replace(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, settings_dir: Path
) -> None:
    checked: list[str] = []

    async def check(self: TibberConnection) -> bool:
        checked.append(self.api_token)
        return self.api_token != "bad"

    monkeypatch.setattr(TibberConnection, "check_token_validity", check)

    assert client.post("/api/ui/settings/tibber-token/check", json={}).json() == {
        "valid": True
    }
    assert checked == [SECRET]
    response = client.post("/api/ui/settings/tibber-token/check", json={"token": "bad"})
    assert response.json() == {"valid": False}

    response = client.put("/api/ui/settings/tibber-token", json={"token": "bad"})
    assert response.status_code == 422
    assert response.json() == {"detail": "Tibber rejected the token"}

    response = client.put("/api/ui/settings/tibber-token", json={"token": "good"})
    assert response.status_code == 200
    assert response.json() == {
        "token_configured": True,
        "valid": True,
        "restart_required": False,
    }
    env_file = settings_dir / "price_driven_switch" / "config" / ".env"
    assert "good" in env_file.read_text()


def test_token_replace_restarts_the_realtime_subscription(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, fake_tibber: FakeTibber
) -> None:
    async def check(self: TibberConnection) -> bool:
        return True

    monkeypatch.setattr(TibberConnection, "check_token_validity", check)
    old = fake_tibber.instance
    assert old is not None and old.api_token == SECRET

    response = client.put("/api/ui/settings/tibber-token", json={"token": "fresh"})
    assert response.status_code == 200
    client.get("/")  # let the new subscription task run

    assert fake_tibber.instance is not old
    assert fake_tibber.instance is not None
    assert fake_tibber.instance.api_token == "fresh"
    assert TibberConnection().api_token == "fresh"
    TibberRealtimeConnection.close.assert_awaited_once()  # type: ignore[attr-defined]


def test_token_not_configured(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TIBBER_TOKEN", "None")
    body = get_json(client, "/api/ui/settings")
    assert body["tibber"] == {"token_configured": False}
    status = get_json(client, "/api/ui/status")
    assert status["tibber_api"]["state"] == "no_token"


# Status -----------------------------------------------------------------------


def test_status_live(client: TestClient, fake_tibber: FakeTibber) -> None:
    fake_tibber.set(900, True, NOW - timedelta(seconds=5))
    body = get_json(client, "/api/ui/status")
    assert body["tibber_api"] == {
        "state": "ok",
        "token_configured": True,
        "prices_fetched_at": "2026-12-07T00:05:00",
        "today_prices": True,
        "tomorrow_prices": False,
    }
    assert body["subscription"] == {
        "connected": True,
        "power_w": 900,
        "last_reading_at": "2026-12-07T14:09:55",
        "reading_age_s": 5.0,
    }
    assert body["power"] == {
        "limiting_enabled": True,
        "budget_kw": 1.0,
        "power_w": 900,
        "headroom_w": 100,
        "last_limiting_event": None,
    }
    assert body["tomorrow"] == {
        "published": False,
        "published_at": None,
        "expected_at": "2026-12-07T13:20:00",
    }
    assert body["last_decision_at"] is None


def test_status_records_decision_and_limiting_event(
    client: TestClient, fake_tibber: FakeTibber
) -> None:
    fake_tibber.set(9100)
    # /api/ reads the real clock; pin the offset so Boiler (0.5) is off by price.
    with patch.object(Prices, "offset_now", new_callable=PropertyMock) as offset:
        offset.return_value = 0.9
        client.get("/api/")
    body = get_json(client, "/api/ui/status")
    assert body["last_decision_at"] is not None
    event = body["power"]["last_limiting_event"]
    assert event["power_w"] == 9100
    assert event["budget_kw"] == 1.0
    # Only Floor was on by price, so only Floor is held off.
    assert event["held_off"] == ["Floor"]


def test_status_stale_and_tomorrow_published(
    client: TestClient, price_cache: PriceCache, fake_tibber: FakeTibber
) -> None:
    fake_tibber.set(0, False)
    price_cache.fetched_at = datetime(2026, 12, 7, 13, 25)
    price_cache.data = api_dict(SPOT_TODAY, SPOT_TODAY)
    body = get_json(client, "/api/ui/status")
    assert body["tomorrow"]["published"] is True
    assert body["tomorrow"]["published_at"] == "2026-12-07T13:25:00"
    assert body["subscription"]["connected"] is False
    assert body["subscription"]["reading_age_s"] is None

    price_cache.fetched_at = datetime(2026, 12, 6, 13, 25)
    body = get_json(client, "/api/ui/status")
    assert body["tibber_api"]["state"] == "stale"
    assert body["tibber_api"]["today_prices"] is False
    assert body["tomorrow"]["published"] is False


def test_status_without_realtime_connection(
    settings_dir: Path, price_cache: PriceCache, fake_tibber: FakeTibber
) -> None:
    # No `with`: the lifespan does not run, so there is no Tibber connection.
    body = TestClient(main_module.app).get("/api/ui/status").json()
    assert body["subscription"]["connected"] is False
    assert body["subscription"]["power_w"] is None
    assert body["power"]["headroom_w"] is None


# Logs -------------------------------------------------------------------------

LOG = """\
2026-12-07 14:00:00 | DEBUG | [POWER] debug detail
2026-12-07 14:00:01 | INFO | [PRICE] Price moderate (0.400)
2026-12-07 14:00:02 | INFO | Subscribed to realtime data from Tibber
2026-12-07 14:00:03 | WARNING | [CONFIG] Added missing GridRent
2026-12-07 14:00:04 | ERROR | something broke
Traceback line one
2026-12-07 14:00:05 | INFO | plain message
"""


def write_log(settings_dir: Path) -> None:
    (settings_dir / "logs").mkdir(exist_ok=True)
    (settings_dir / "logs" / "fast_api.log").write_text(LOG, encoding="utf-8")


def test_logs_default_info_all(client: TestClient, settings_dir: Path) -> None:
    write_log(settings_dir)
    body = get_json(client, "/api/ui/logs")
    assert body["file_found"] is True
    assert [line["level"] for line in body["lines"]] == [
        "INFO",
        "INFO",
        "WARNING",
        "ERROR",
        "INFO",
    ]
    assert body["lines"][0] == {
        "time": "2026-12-07T14:00:01",
        "level": "INFO",
        "category": "SWITCH",
        "message": "[PRICE] Price moderate (0.400)",
    }
    assert [line["category"] for line in body["lines"]] == [
        "SWITCH",
        "TIBBER",
        "SYSTEM",
        "OTHER",
        "OTHER",
    ]
    assert body["lines"][3]["message"] == "something broke\nTraceback line one"


def test_logs_filters_and_limit(client: TestClient, settings_dir: Path) -> None:
    write_log(settings_dir)
    body = get_json(client, "/api/ui/logs?level=DEBUG&category=SWITCH")
    assert [line["message"] for line in body["lines"]] == [
        "[POWER] debug detail",
        "[PRICE] Price moderate (0.400)",
    ]
    body = get_json(client, "/api/ui/logs?level=WARNING")
    assert [line["level"] for line in body["lines"]] == ["WARNING", "ERROR"]
    body = get_json(client, "/api/ui/logs?lines=2&level=DEBUG")
    assert [line["message"] for line in body["lines"]][-1] == "plain message"
    assert len(body["lines"]) == 2
    assert client.get("/api/ui/logs?lines=0").status_code == 422
    assert client.get("/api/ui/logs?category=NOPE").status_code == 422


def test_logs_redact_the_token(client: TestClient, settings_dir: Path) -> None:
    (settings_dir / "logs").mkdir(exist_ok=True)
    (settings_dir / "logs" / "fast_api.log").write_text(
        f"2026-12-07 14:00:00 | INFO | token is {SECRET}\n", encoding="utf-8"
    )
    body = get_json(client, "/api/ui/logs")
    assert body["lines"][0]["message"] == "token is [redacted]"


def test_token_check_without_stored_token_does_not_call_tibber(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TIBBER_TOKEN", "None")
    check = AsyncMock(return_value=True)
    monkeypatch.setattr(TibberConnection, "check_token_validity", check)
    response = client.post("/api/ui/settings/tibber-token/check", json={})
    assert response.json() == {"valid": False}
    check.assert_not_awaited()


def test_logs_missing_file(client: TestClient) -> None:
    assert get_json(client, "/api/ui/logs") == {"file_found": False, "lines": []}


# Contract ---------------------------------------------------------------------


def test_openapi_lists_ui_paths(client: TestClient) -> None:
    paths = get_json(client, "/openapi.json")["paths"]
    ui = {p: sorted(ops) for p, ops in paths.items() if p.startswith("/api/ui/")}
    assert ui == {
        "/api/ui/prices": ["get"],
        "/api/ui/schedule": ["get"],
        "/api/ui/schedule/preview": ["post"],
        "/api/ui/settings": ["get"],
        "/api/ui/settings/appliances": ["get", "post"],
        "/api/ui/settings/appliances/{name}": ["delete", "put"],
        "/api/ui/settings/power-limit": ["put"],
        "/api/ui/settings/price": ["put"],
        "/api/ui/settings/grid-rent": ["put"],
        "/api/ui/settings/stagger": ["put"],
        "/api/ui/settings/capacity": ["put"],
        "/api/ui/settings/history": ["put"],
        "/api/ui/settings/tibber-token": ["put"],
        "/api/ui/settings/tibber-token/check": ["post"],
        "/api/ui/status": ["get"],
        "/api/ui/logs": ["get"],
        "/api/ui/overrides/{name}": ["get"],
        "/api/ui/overrides/{name}/{day}": ["delete"],
        "/api/ui/overrides/{name}/{day}/{hour}": ["put"],
        "/api/ui/history/status": ["get"],
        "/api/ui/history/profile": ["get"],
        "/api/ui/history/peaks": ["get"],
        "/api/ui/capacity": ["get"],
    }


def test_no_ui_endpoint_returns_the_token(
    client: TestClient,
    settings_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_tibber: FakeTibber,
) -> None:
    monkeypatch.setattr(
        TibberConnection, "check_token_validity", AsyncMock(return_value=True)
    )
    write_log(settings_dir)
    fake_tibber.set(9100, True, NOW)
    client.get("/api/")
    paths = get_json(client, "/openapi.json")["paths"]
    bodies: list[str] = []
    appliance = {"name": "Spa", "setpoint": 0.5, "power_kw": 1.0, "priority": 1}
    for path, ops in paths.items():
        if not path.startswith("/api/ui/"):
            continue
        if "get" in ops:
            for query in ("", "?day=tomorrow"):
                bodies.append(client.get(path + query).text)
    bodies.append(client.post("/api/ui/settings/appliances", json=appliance).text)
    bodies.append(client.put("/api/ui/settings/appliances/Spa", json=appliance).text)
    bodies.append(
        client.put(
            "/api/ui/settings/power-limit", json={"enabled": True, "budget_kw": 2}
        ).text
    )
    bodies.append(
        client.put(
            "/api/ui/settings/price",
            json={
                "include_grid_rent": True,
                "norgespris_rate": 50,
                "energy_source": "spot",
            },
        ).text
    )
    bodies.append(client.get("/api/ui/settings").text)
    bodies.append(client.post("/api/ui/settings/tibber-token/check", json={}).text)
    replaced = client.put("/api/ui/settings/tibber-token", json={"token": SECRET})
    bodies.append(replaced.text)
    bodies.append(client.get("/api/ui/settings").text)
    bodies.append(client.get("/openapi.json").text)
    assert len(bodies) > 15
    for body in bodies:
        assert SECRET not in body


# Cheapest-hours mode (PDS-070) --------------------------------------------------
# Today's totals in øre: night hours 0-7 are 80-87 and 20-23 are 100-103 (spot
# plus 30), day hours 8-19 are 118-129 (spot plus 60). The 3 cheapest are 0-2.

TANK = {
    "name": "Floor",
    "mode": "cheapest_hours",
    "setpoint": 1.0,
    "hours_per_day": 3,
    "spread": 0.0,
    "power_kw": 0.8,
    "priority": 1,
}


def set_tank(client: TestClient, **fields: Any) -> dict:
    response = client.put("/api/ui/settings/appliances/Floor", json=TANK | fields)
    assert response.status_code == 200, response.text
    return response.json()


def test_cheapest_hours_appliance_is_stored_and_read(
    client: TestClient, settings_dir: Path
) -> None:
    assert set_tank(client) == TANK | NO_LIMITS
    assert saved_settings(settings_dir)["Appliances"]["Floor"] == {
        "Setpoint": 1.0,
        "Power": 0.8,
        "Priority": 1,
        "Mode": "cheapest_hours",
        "HoursPerDay": 3,
        "Spread": 0.0,
    }
    floor = get_json(client, "/api/ui/settings")["appliances"][1]
    assert floor == TANK | NO_LIMITS

    # Back to price_limit: the stale hours are dropped, the mode is stored.
    back = TANK | {"mode": "price_limit", "hours_per_day": None}
    assert client.put("/api/ui/settings/appliances/Floor", json=back).is_success
    stored = saved_settings(settings_dir)["Appliances"]["Floor"]
    assert stored["Mode"] == "price_limit"
    assert "HoursPerDay" not in stored


@pytest.mark.parametrize(
    "fields",
    [
        {"hours_per_day": 0},
        {"hours_per_day": 25},
        {"hours_per_day": None},
        {"spread": 1.5},
        {"spread": -0.1},
        {"mode": "sometimes"},
    ],
)
def test_cheapest_hours_fields_are_validated(
    client: TestClient, settings_dir: Path, fields: dict
) -> None:
    before = saved_settings(settings_dir)
    response = client.put("/api/ui/settings/appliances/Floor", json=TANK | fields)
    assert response.status_code == 422
    new = TANK | {"name": "New"} | fields
    assert client.post("/api/ui/settings/appliances", json=new).status_code == 422
    assert saved_settings(settings_dir) == before


def test_schedule_reports_cheapest_hours_mode_and_reason(client: TestClient) -> None:
    set_tank(client)
    boiler, floor = get_json(client, "/api/ui/schedule")["appliances"]
    assert floor["mode"] == "cheapest_hours"
    assert floor["hours_per_day"] == 3
    assert floor["spread"] == 0.0
    assert floor["cutoff"] is None
    assert floor["hours"] == [h < 3 for h in range(24)]
    # 14:10 is not among the chosen hours; tomorrow is unpublished.
    assert floor["current"] == {
        "on": False,
        "price_on": False,
        "reason": "not_cheapest_hours",
        "next_change": None,
    }
    assert boiler["mode"] == "price_limit"
    assert boiler["hours_per_day"] is None
    assert boiler["current"]["reason"] == "above_limit"


def test_schedule_cheapest_hours_on_and_held_off(client: TestClient) -> None:
    set_tank(client, hours_per_day=24)
    floor = get_json(client, "/api/ui/schedule")["appliances"][1]
    assert floor["current"]["reason"] == "cheapest_hours"
    state = client.app.state.pds  # type: ignore[attr-defined]
    state.previous_switch_states = pd.DataFrame(
        {"Setpoint": [0.5, 1.0], "Power": [1.5, 0.8], "Priority": [2, 1]}
        | {"on": [False, False]},
        index=pd.Index(["Boiler", "Floor"], name="Appliance"),
    )
    floor = get_json(client, "/api/ui/schedule")["appliances"][1]
    assert floor["current"]["reason"] == "held_off"


def test_api_switches_cheapest_hours_appliance_by_the_clock(
    client: TestClient, fake_tibber: FakeTibber
) -> None:
    set_tank(client)
    fake_tibber.set(0)  # no power limiting
    with patch.object(Prices, "offset_now", new_callable=PropertyMock) as offset:
        offset.return_value = 0.9
        with freeze_time("2026-12-07 01:30"):
            night = client.get("/api/")
        with freeze_time("2026-12-07 14:10"):
            day = client.get("/api/")
            single = client.get("/appliance/Floor")
    # Same shape as before: appliance name -> 0/1.
    assert night.json() == {"Boiler": 0, "Floor": 1}
    assert day.json() == {"Boiler": 0, "Floor": 0}
    assert single.json() == 0


def test_preview_cheapest_hours_does_not_save(
    client: TestClient, settings_dir: Path
) -> None:
    before = saved_settings(settings_dir)
    response = client.post(
        "/api/ui/schedule/preview",
        json={"mode": "cheapest_hours", "hours_per_day": 3, "spread": 0.0},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "day": "today",
        "date": "2026-12-07",
        "published": True,
        "hours": [h < 3 for h in range(24)],
        "summary": {
            "hours_on": 3,
            "average_on_price": 81.0,
            "day_average_price": 106.5,
            "longest_break": 21,
        },
        "warnings": [],
        "cutoff": None,
        "forced": [None] * 24,
        "moved": [],
    }
    assert saved_settings(settings_dir) == before


def test_preview_spread_and_price_limit(client: TestClient) -> None:
    body = client.post(
        "/api/ui/schedule/preview",
        json={"mode": "cheapest_hours", "hours_per_day": 3, "spread": 1.0},
    ).json()
    # Gaps of exactly 7: f, f+8, f+16. f = 4 costs 84 + 122 + 100, the least.
    assert [h for h, on in enumerate(body["hours"]) if on] == [4, 12, 20]
    assert body["summary"]["longest_break"] == 7

    body = client.post(
        "/api/ui/schedule/preview", json={"mode": "price_limit", "setpoint": 0.5}
    ).json()
    assert body["hours"] == [h < 8 or h >= 20 for h in range(24)]
    assert body["summary"]["hours_on"] == 12
    assert body["summary"]["average_on_price"] == 89.5
    assert body["summary"]["longest_break"] == 12


def test_preview_price_limit_cutoff_follows_the_draft_setpoint(
    client: TestClient,
) -> None:
    # Same threshold as the saved schedule's cutoff for setpoint 0.5.
    body = client.post(
        "/api/ui/schedule/preview", json={"mode": "price_limit", "setpoint": 0.5}
    ).json()
    assert body["cutoff"] == 118.0
    unpublished = client.post(
        "/api/ui/schedule/preview",
        json={"mode": "price_limit", "setpoint": 0.5, "day": "tomorrow"},
    ).json()
    assert unpublished["cutoff"] is None


def test_preview_tomorrow_unpublished(client: TestClient) -> None:
    body = client.post(
        "/api/ui/schedule/preview",
        json={"mode": "cheapest_hours", "hours_per_day": 3, "day": "tomorrow"},
    ).json()
    assert body["published"] is False
    assert body["hours"] == []
    assert body["summary"] == {
        "hours_on": 0,
        "average_on_price": None,
        "day_average_price": None,
        "longest_break": 0,
    }


@pytest.mark.parametrize(
    "body",
    [
        {"mode": "cheapest_hours"},
        {"mode": "cheapest_hours", "hours_per_day": 0},
        {"mode": "cheapest_hours", "hours_per_day": 3, "spread": 2},
        {"mode": "price_limit", "setpoint": 1.5},
        {"mode": "price_limit", "setpoint": 0.5, "day": "yesterday"},
    ],
)
def test_preview_validates(client: TestClient, body: dict) -> None:
    assert client.post("/api/ui/schedule/preview", json=body).status_code == 422


# Day/night window limits (PDS-051) --------------------------------------------
# Fixture tariff: night 20-08, day 08-20. Totals: night 80 + h, day 110 + h øre.

NO_LIMITS = {
    "day_min_hours": 0,
    "day_max_hours": None,
    "night_min_hours": 0,
    "night_max_hours": None,
}


def test_window_limits_are_stored_and_read(
    client: TestClient, settings_dir: Path
) -> None:
    limits = {"day_min_hours": 2, "day_max_hours": 6, "night_max_hours": 12}
    assert set_tank(client, **limits) == TANK | NO_LIMITS | limits
    stored = saved_settings(settings_dir)["Appliances"]["Floor"]
    assert stored["DayMinHours"] == 2
    assert stored["DayMaxHours"] == 6
    assert stored["NightMaxHours"] == 12
    assert "NightMinHours" not in stored  # defaults are not written
    floor = get_json(client, "/api/ui/settings")["appliances"][1]
    assert floor == TANK | NO_LIMITS | limits

    # Clearing the limits drops the stored keys.
    set_tank(client, **NO_LIMITS)
    stored = saved_settings(settings_dir)["Appliances"]["Floor"]
    assert not {"DayMinHours", "DayMaxHours", "NightMaxHours"} & set(stored)


@pytest.mark.parametrize(
    "fields",
    [
        {"day_min_hours": -1},
        {"night_max_hours": 25},
        {"day_min_hours": 5, "day_max_hours": 4},
        {"night_min_hours": 3, "night_max_hours": 2},
    ],
)
def test_window_limits_are_validated(
    client: TestClient, settings_dir: Path, fields: dict
) -> None:
    before = saved_settings(settings_dir)
    response = client.put("/api/ui/settings/appliances/Floor", json=TANK | fields)
    assert response.status_code == 422
    body = {"mode": "cheapest_hours", "hours_per_day": 3} | fields
    assert client.post("/api/ui/schedule/preview", json=body).status_code == 422
    assert saved_settings(settings_dir) == before


def test_schedule_cheapest_hours_with_a_day_minimum(client: TestClient) -> None:
    set_tank(client, day_min_hours=1)
    floor = get_json(client, "/api/ui/schedule")["appliances"][1]
    assert floor["day_min_hours"] == 1
    assert [h for h, on in enumerate(floor["hours"]) if on] == [0, 1, 8]
    assert floor["warnings"] == []
    assert floor["current"]["reason"] == "not_cheapest_hours"


@pytest.mark.parametrize(
    ("fields", "on_hours", "price_on", "reason"),
    [
        # Setpoint 0: only hour 00 by price; the day minimum adds 08-14.
        (
            {"setpoint": 0.0, "day_min_hours": 7},
            [0, 8, 9, 10, 11, 12, 13, 14],
            True,
            "window_minimum",
        ),
        # Setpoint 1: on all day; the day maximum keeps the cheapest 08-11.
        (
            {"setpoint": 1.0, "day_max_hours": 4},
            [*range(8), 8, 9, 10, 11, 20, 21, 22, 23],
            False,
            "window_maximum",
        ),
    ],
)
def test_schedule_price_limit_with_window_limits(
    client: TestClient,
    fields: dict,
    on_hours: list[int],
    price_on: bool,
    reason: str,
) -> None:
    set_tank(client, mode="price_limit", hours_per_day=None, **fields)
    floor = get_json(client, "/api/ui/schedule")["appliances"][1]
    assert [h for h, on in enumerate(floor["hours"]) if on] == on_hours
    assert floor["current"]["price_on"] is price_on
    assert floor["current"]["reason"] == reason


def test_api_switches_by_the_window_limits(
    client: TestClient, fake_tibber: FakeTibber
) -> None:
    set_tank(
        client, mode="price_limit", hours_per_day=None, setpoint=0.0, day_min_hours=7
    )
    fake_tibber.set(0)  # no power limiting
    with patch.object(Prices, "offset_now", new_callable=PropertyMock) as offset:
        offset.return_value = 0.9
        with freeze_time("2026-12-07 14:10"):
            day = client.get("/api/")
        with freeze_time("2026-12-07 16:10"):
            later = client.get("/api/")
    assert day.json() == {"Boiler": 0, "Floor": 1}
    assert later.json() == {"Boiler": 0, "Floor": 0}


def test_preview_window_limits_and_warnings(client: TestClient) -> None:
    body = client.post(
        "/api/ui/schedule/preview",
        json={
            "mode": "cheapest_hours",
            "hours_per_day": 3,
            "spread": 0.0,
            "day_min_hours": 2,
            "night_min_hours": 2,
        },
    ).json()
    assert [h for h, on in enumerate(body["hours"]) if on] == [0, 1, 8, 9]
    assert body["warnings"] == ["minimums_exceed_total"]
    assert body["summary"]["hours_on"] == 4


# Manual hour overrides (PDS-052) -----------------------------------------------
# NOW is 14:10, so hour 14 is the current hour and 15 the first that can change.

FORCED_NOW = (
    '{"Boiler": {"2026-12-07": {"14": "on"}}, "Floor": {"2026-12-07": {"14": "off"}}}'
)


def overrides_file(settings_dir: Path) -> Path:
    return settings_dir / "price_driven_switch" / "config" / "overrides.json"


def put_override(client: TestClient, name: str, day: str, hour: int, state: str) -> Any:
    return client.put(f"/api/ui/overrides/{name}/{day}/{hour}", json={"state": state})


def test_overrides_start_empty(client: TestClient) -> None:
    assert get_json(client, "/api/ui/overrides/Boiler") == {
        "name": "Boiler",
        "today": {"day": "today", "date": "2026-12-07", "hours": []},
        "tomorrow": {"day": "tomorrow", "date": "2026-12-08", "hours": []},
    }


def test_override_set_read_and_clear(client: TestClient, settings_dir: Path) -> None:
    response = put_override(client, "Boiler", "today", 16, "on")
    assert response.status_code == 200, response.text
    assert response.json()["today"]["hours"] == [{"hour": 16, "state": "on"}]
    # Tomorrow is allowed before its prices are published.
    put_override(client, "Boiler", "tomorrow", 3, "off")
    put_override(client, "Boiler", "today", 18, "off")

    body = get_json(client, "/api/ui/overrides/Boiler")
    assert body["today"]["hours"] == [
        {"hour": 16, "state": "on"},
        {"hour": 18, "state": "off"},
    ]
    assert body["tomorrow"]["hours"] == [{"hour": 3, "state": "off"}]
    assert overrides_file(settings_dir).exists()
    # Overrides never go into settings.toml.
    assert "Overrides" not in saved_settings(settings_dir)

    body = put_override(client, "Boiler", "today", 16, "auto").json()
    assert body["today"]["hours"] == [{"hour": 18, "state": "off"}]

    response = client.delete("/api/ui/overrides/Boiler/today")
    assert response.status_code == 200, response.text
    assert response.json()["today"]["hours"] == []
    assert response.json()["tomorrow"]["hours"] == [{"hour": 3, "state": "off"}]


def test_clear_all_keeps_current_and_past_hours(
    client: TestClient, settings_dir: Path
) -> None:
    # PDS-082: like a single PUT, Clear all cannot change the current hour (14)
    # or earlier ones; only the hours still ahead are cleared.
    overrides_file(settings_dir).write_text(
        '{"Boiler": {"2026-12-07": {"3": "off", "14": "on", "15": "on", "20": "off"},'
        ' "2026-12-08": {"14": "on"}}}'
    )
    response = client.delete("/api/ui/overrides/Boiler/today")
    assert response.status_code == 200, response.text
    assert response.json()["today"]["hours"] == [
        {"hour": 3, "state": "off"},
        {"hour": 14, "state": "on"},
    ]
    # Tomorrow has no current hour: Clear all removes every hour.
    response = client.delete("/api/ui/overrides/Boiler/tomorrow")
    assert response.json()["tomorrow"]["hours"] == []


@pytest.mark.parametrize("hour", [0, 13, 14])
def test_override_of_current_or_past_hour_is_422(client: TestClient, hour: int) -> None:
    response = put_override(client, "Boiler", "today", hour, "on")
    assert response.status_code == 422
    assert get_json(client, "/api/ui/overrides/Boiler")["today"]["hours"] == []


@pytest.mark.parametrize(
    ("url", "body"),
    [
        ("/api/ui/overrides/Boiler/today/24", {"state": "on"}),
        ("/api/ui/overrides/Boiler/today/-1", {"state": "on"}),
        ("/api/ui/overrides/Boiler/yesterday/16", {"state": "on"}),
        ("/api/ui/overrides/Boiler/today/16", {"state": "maybe"}),
    ],
)
def test_override_validates(client: TestClient, url: str, body: dict) -> None:
    assert client.put(url, json=body).status_code == 422


def test_override_unknown_appliance_is_404(client: TestClient) -> None:
    assert client.get("/api/ui/overrides/Sauna").status_code == 404
    assert put_override(client, "Sauna", "today", 16, "on").status_code == 404
    assert client.delete("/api/ui/overrides/Sauna/today").status_code == 404


def test_schedule_shows_forced_hours(client: TestClient) -> None:
    # Boiler is off 8-19 by price; force 16 on and 21 off.
    put_override(client, "Boiler", "today", 16, "on")
    put_override(client, "Boiler", "today", 21, "off")
    boiler = get_json(client, "/api/ui/schedule")["appliances"][0]
    expected = [(h < 8 or h >= 20 or h == 16) and h != 21 for h in range(24)]
    assert boiler["hours"] == expected
    forced: list[str | None] = [None] * 24
    forced[16], forced[21] = "on", "off"
    assert boiler["forced"] == forced
    # The next change is the forced-on hour.
    assert boiler["current"]["next_change"] == "2026-12-07T16:00:00"
    # Overrides do not change the mode settings.
    assert boiler["setpoint"] == 0.5


def test_schedule_current_hour_forced_and_held_off(
    client: TestClient, settings_dir: Path
) -> None:
    # The current hour cannot be set through the API; an override made
    # earlier in the day is on file.
    overrides_file(settings_dir).write_text(FORCED_NOW)
    boiler, floor = get_json(client, "/api/ui/schedule")["appliances"]
    assert boiler["current"]["price_on"] is True
    assert boiler["current"]["reason"] == "forced_on"
    assert floor["current"]["on"] is False
    assert floor["current"]["reason"] == "forced_off"

    state = client.app.state.pds  # type: ignore[attr-defined]
    state.previous_switch_states = pd.DataFrame(
        {"Setpoint": [0.5, 1.0], "Power": [1.5, 0.8], "Priority": [2, 1]}
        | {"on": [False, False]},
        index=pd.Index(["Boiler", "Floor"], name="Appliance"),
    )
    boiler = get_json(client, "/api/ui/schedule")["appliances"][0]
    assert boiler["current"]["reason"] == "held_off"


def test_api_follows_overrides_and_power_limiting_wins(
    client: TestClient, settings_dir: Path, fake_tibber: FakeTibber
) -> None:
    overrides_file(settings_dir).write_text(FORCED_NOW)
    fake_tibber.set(0)  # no power limiting
    with patch.object(Prices, "offset_now", new_callable=PropertyMock) as offset:
        offset.return_value = 0.9
        with freeze_time("2026-12-07 14:10"):
            forced = client.get("/api/")
            single = client.get("/appliance/Boiler")
        with freeze_time("2026-12-07 15:10"):
            later = client.get("/api/")
    # Same shape as before: appliance name -> 0/1.
    assert forced.json() == {"Boiler": 1, "Floor": 0}
    assert single.json() == 1
    assert later.json() == {"Boiler": 0, "Floor": 1}

    fake_tibber.set(9100)  # over the 1 kW budget
    with patch.object(Prices, "offset_now", new_callable=PropertyMock) as offset:
        offset.return_value = 0.9
        with freeze_time("2026-12-07 14:20"):
            limited = client.get("/api/")
    assert limited.json() == {"Boiler": 0, "Floor": 0}
    event = get_json(client, "/api/ui/status")["power"]["last_limiting_event"]
    assert event["held_off"] == ["Boiler"]


def test_preview_with_draft_overrides(client: TestClient) -> None:
    body = client.post(
        "/api/ui/schedule/preview",
        json={
            "mode": "cheapest_hours",
            "hours_per_day": 3,
            "spread": 0.0,
            "overrides": [{"hour": 1, "state": "off"}, {"hour": 10, "state": "on"}],
        },
    ).json()
    # The scheduler still picks 0-2 (HoursPerDay unchanged); overrides replace.
    assert [h for h, on in enumerate(body["hours"]) if on] == [0, 2, 10]
    assert body["forced"][1] == "off"
    assert body["forced"][10] == "on"
    assert body["forced"].count(None) == 22
    # The summary counts the hours as shown.
    assert body["summary"]["hours_on"] == 3


# Staggered appliances (PDS-092) ----------------------------------------------
# Totals: night 0-7 at 80-87 øre, 20-23 at 100-103, day 8-19 at 118-129; range
# 49 øre. Boiler (1.5 kW, priority 2) and Floor (0.8 kW, priority 1) both want
# the 3 cheapest hours; under a 2 kW cap they cannot share them, and with a 50 %
# tolerance hours 3-5 count as near-equal, so Floor moves there.

STAGGER = {"enabled": True, "tolerance": 0.5, "baseline_kw": 0.0}


def stagger_both(client: TestClient) -> None:
    boiler = TANK | {"name": "Boiler", "power_kw": 1.5, "priority": 2}
    assert client.put("/api/ui/settings/appliances/Boiler", json=boiler).is_success
    set_tank(client)
    limit = {"enabled": True, "budget_kw": 2.0}
    assert client.put("/api/ui/settings/power-limit", json=limit).is_success
    response = client.put("/api/ui/settings/stagger", json=STAGGER)
    assert response.status_code == 200, response.text
    assert response.json() == STAGGER


def test_stagger_settings_default_off_and_write(
    client: TestClient, settings_dir: Path
) -> None:
    assert get_json(client, "/api/ui/settings")["stagger"] == {
        "enabled": False,
        "tolerance": 0.05,
        "baseline_kw": 0.0,
    }
    body = {"enabled": True, "tolerance": 0.2, "baseline_kw": 0.7}
    assert client.put("/api/ui/settings/stagger", json=body).json() == body
    section = saved_settings(settings_dir)["Settings"]
    assert (section["Stagger"], section["StaggerTolerance"]) == (True, 0.2)
    assert section["BaselineKw"] == 0.7
    assert get_json(client, "/api/ui/settings")["stagger"] == body


@pytest.mark.parametrize(
    "body",
    [
        {"enabled": True, "tolerance": 1.5, "baseline_kw": 0.0},
        {"enabled": True, "tolerance": 0.1, "baseline_kw": -1.0},
    ],
)
def test_stagger_settings_are_validated(
    client: TestClient, settings_dir: Path, body: dict
) -> None:
    before = saved_settings(settings_dir)
    assert client.put("/api/ui/settings/stagger", json=body).status_code == 422
    assert saved_settings(settings_dir) == before


def test_schedule_staggers_and_reports_moved_hours(client: TestClient) -> None:
    stagger_both(client)
    boiler, floor = get_json(client, "/api/ui/schedule")["appliances"]
    assert [h for h, on in enumerate(boiler["hours"]) if on] == [0, 1, 2]
    assert [h for h, on in enumerate(floor["hours"]) if on] == [3, 4, 5]
    assert boiler["moved"] == []
    assert floor["moved"] == [{"hour": h, "avoided": ["Boiler"]} for h in (0, 1, 2)]
    assert floor["warnings"] == []


def test_preview_and_schedule_come_from_the_same_planner(client: TestClient) -> None:
    stagger_both(client)
    floor = get_json(client, "/api/ui/schedule")["appliances"][1]
    draft = TANK | {"day": "today"}
    preview = client.post("/api/ui/schedule/preview", json=draft).json()
    assert preview["hours"] == floor["hours"]
    assert preview["moved"] == floor["moved"]
    # A draft priority above Boiler's takes the cheap hours back.
    preview = client.post(
        "/api/ui/schedule/preview", json=draft | {"priority": 3}
    ).json()
    assert [h for h, on in enumerate(preview["hours"]) if on] == [0, 1, 2]
    assert preview["moved"] == []


def test_switches_follow_the_staggered_schedule_with_the_same_shape(
    client: TestClient, fake_tibber: FakeTibber
) -> None:
    stagger_both(client)
    fake_tibber.set(0)  # no power limiting
    with freeze_time("2026-12-07 01:30"):
        early = client.get("/api/")
    with freeze_time("2026-12-07 04:30"):
        later = client.get("/api/")
        single = client.get("/appliance/Floor")
    assert early.json() == {"Boiler": 1, "Floor": 0}
    assert later.json() == {"Boiler": 0, "Floor": 1}
    assert single.json() == 1


def test_status_reports_app_version(client: TestClient) -> None:
    from price_driven_switch.backend.app_version import app_version

    body = client.get("/api/ui/status").json()
    assert body["version"] == app_version() != "unknown"
