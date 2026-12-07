"""Characterization tests for the public HTTP contract of the FastAPI app.

They pin paths, methods, status codes, JSON bodies and the 404 detail text so the
API layer can be restructured without changing behaviour. Only the boundaries
that survive any restructure are mocked: the settings file on disk (via a
temporary working directory), the price cache (`PriceFile.load_prices`), the
price offset (`Prices.offset_now`) and the Tibber realtime connection
(`TibberRealtimeConnection.subscribe_to_realtime_data` / `close`).

Settings fixture (tests/fixtures/settings_test.toml): three appliances, all with
Setpoint 1, MaxPower 1.0 kW; priorities Floor (1, 0.8 kW) < Boiler 2 (2, 1.0 kW)
< Boiler 1 (3, 1.5 kW).
"""

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, PropertyMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import price_driven_switch.__main__ as main_module
from price_driven_switch.backend.price_file import PriceFile
from price_driven_switch.backend.prices import Prices
from price_driven_switch.backend.tibber_connection import TibberRealtimeConnection

pytestmark = pytest.mark.integration

FIXTURE_SETTINGS = Path(__file__).parents[1] / "fixtures" / "settings_test.toml"

ALL_ON = {"Boiler 1": 1, "Boiler 2": 1, "Floor": 1}
ALL_OFF = {"Boiler 1": 0, "Boiler 2": 0, "Floor": 0}
ONLY_FLOOR_ON = {"Boiler 1": 0, "Boiler 2": 0, "Floor": 1}

EXPECTED_PATHS = {
    "/": ["get"],
    "/api/": ["get"],
    "/subscription_info": ["get"],
    "/previous_setpoints": ["get"],
    "/appliances": ["get"],
    "/appliance/{appliance_name}": ["get"],
    "/appliance/{appliance_name}/previous": ["get"],
}
# The UI API (tests/acceptance/test_ui_api.py) lives under its own prefix; every
# other path must stay exactly EXPECTED_PATHS.
UI_PREFIX = "/api/ui/"


def switch_paths(schema_paths: dict[str, Any]) -> dict[str, list[str]]:
    return {
        path: sorted(ops)
        for path, ops in schema_paths.items()
        if not path.startswith(UI_PREFIX)
    }


class FakeTibber:
    """Holds what the patched realtime subscription should report."""

    def __init__(self) -> None:
        self.power_reading = 0
        self.subscription_status = False
        self.instance: TibberRealtimeConnection | None = None
        self.close = AsyncMock()

    def set(self, power_reading: int, subscription_status: bool = True) -> None:
        self.power_reading = power_reading
        self.subscription_status = subscription_status
        if self.instance is not None:
            self.instance.power_reading = power_reading
            self.instance.subscription_status = subscription_status


@pytest.fixture
def settings_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    config_dir = tmp_path / "price_driven_switch" / "config"
    config_dir.mkdir(parents=True)
    shutil.copy(FIXTURE_SETTINGS, config_dir / "settings.toml")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def fake_tibber() -> Iterator[FakeTibber]:
    fake = FakeTibber()

    async def fake_subscribe(self: TibberRealtimeConnection) -> None:
        fake.instance = self
        self.power_reading = fake.power_reading
        self.subscription_status = fake.subscription_status

    with (
        patch.object(
            TibberRealtimeConnection, "subscribe_to_realtime_data", fake_subscribe
        ),
        patch.object(TibberRealtimeConnection, "close", fake.close),
    ):
        yield fake


@pytest.fixture
def offset() -> Iterator[PropertyMock]:
    with (
        patch.object(PriceFile, "load_prices", AsyncMock(return_value={})),
        patch.object(Prices, "offset_now", new_callable=PropertyMock) as mock_offset,
    ):
        mock_offset.return_value = 0.4
        yield mock_offset


@pytest.fixture
def fresh_app_state(monkeypatch: pytest.MonkeyPatch) -> None:
    """Forget application state left behind by earlier tests in this process."""
    # Reset to "no state yet"; monkeypatch restores whatever was there afterwards,
    # so the Tibber fake started by this test's lifespan does not leak out.
    monkeypatch.setattr(main_module.app.state, "pds", None, raising=False)


@pytest.fixture
def client(
    settings_dir: Path,
    fake_tibber: FakeTibber,
    offset: PropertyMock,
    fresh_app_state: None,
) -> Iterator[TestClient]:
    with TestClient(main_module.app) as test_client:
        # Let the patched subscription task run so it records the instance.
        test_client.get("/")
        yield test_client


def get_json(client: TestClient, url: str) -> Any:
    response = client.get(url)
    assert response.status_code == 200, response.text
    return response.json()


def test_root_returns_exact_payload(client: TestClient) -> None:
    assert get_json(client, "/") == {
        "message": "Price-Driven Switch API",
        "endpoints": {
            "all_states": "/api/",
            "appliances": "/appliances",
            "individual": "/appliance/{name}",
            "subscription": "/subscription_info",
        },
    }


def test_api_states_without_tibber_reading_are_price_only(
    client: TestClient, fake_tibber: FakeTibber
) -> None:
    fake_tibber.set(0)
    assert get_json(client, "/api/") == ALL_ON


def test_api_states_power_limited_when_reading_exceeds_limit(
    client: TestClient, fake_tibber: FakeTibber
) -> None:
    fake_tibber.set(9100)
    assert get_json(client, "/api/") == ALL_OFF


def test_api_previous_states_persist_across_calls(
    client: TestClient, fake_tibber: FakeTibber
) -> None:
    fake_tibber.set(9100)
    assert get_json(client, "/api/") == ALL_OFF
    # 900 W reserve: only Floor (0.8 kW) fits back in from the all-off state.
    fake_tibber.set(100)
    assert get_json(client, "/api/") == ONLY_FLOOR_ON


def test_subscription_info_not_connected_payload(
    settings_dir: Path, offset: PropertyMock, fresh_app_state: None
) -> None:
    # No `with`: lifespan does not run, so there is no Tibber connection.
    response = TestClient(main_module.app).get("/subscription_info")
    assert response.status_code == 200
    assert response.json() == {
        "power_reading": 0,
        "subscription_status": "Not connected",
    }


def test_subscription_info_live_payload(
    client: TestClient, fake_tibber: FakeTibber
) -> None:
    fake_tibber.set(2345, subscription_status=True)
    # Observed: the `int | str` response annotation coerces True to 1.
    assert get_json(client, "/subscription_info") == {
        "power_reading": 2345,
        "subscription_status": 1,
    }


def test_previous_setpoints_ignores_power_limit(
    client: TestClient, fake_tibber: FakeTibber
) -> None:
    fake_tibber.set(9100)
    assert get_json(client, "/previous_setpoints") == ALL_ON


def test_previous_setpoints_follow_price_offset(
    client: TestClient, offset: PropertyMock
) -> None:
    offset.return_value = 1.5
    assert get_json(client, "/previous_setpoints") == ALL_OFF


def test_appliances_url_safe_names_in_settings_order(client: TestClient) -> None:
    assert get_json(client, "/appliances") == {
        "appliances": ["Boiler_1", "Boiler_2", "Floor"]
    }


def test_appliance_state_by_url_safe_name(
    client: TestClient, fake_tibber: FakeTibber
) -> None:
    fake_tibber.set(9100)
    assert get_json(client, "/appliance/Boiler_1") == 0
    fake_tibber.set(0)
    assert get_json(client, "/appliance/Boiler_1") == 1


def test_appliance_unknown_404_exact_detail(client: TestClient) -> None:
    response = client.get("/appliance/Non_Existent")
    assert response.status_code == 404
    assert response.json() == {"detail": "Appliance 'Non Existent' not found"}


def test_appliance_unknown_404_still_updates_previous_states(
    client: TestClient, fake_tibber: FakeTibber
) -> None:
    fake_tibber.set(9100)
    assert get_json(client, "/api/") == ALL_OFF
    # 900 W reserve: Floor comes back on; the 404 call still records that.
    fake_tibber.set(100)
    assert client.get("/appliance/Nope").status_code == 404
    # 500 W reserve would not let Floor back on from all-off, so Floor being on
    # proves the 404 request updated the previous states.
    fake_tibber.set(500)
    assert get_json(client, "/api/") == ONLY_FLOOR_ON


def test_appliance_previous_state(
    client: TestClient, fake_tibber: FakeTibber, offset: PropertyMock
) -> None:
    fake_tibber.set(9100)
    assert get_json(client, "/appliance/Floor/previous") == 1
    offset.return_value = 1.5
    assert get_json(client, "/appliance/Floor/previous") == 0
    response = client.get("/appliance/Nope/previous")
    assert response.status_code == 404
    assert response.json() == {"detail": "Appliance 'Nope' not found"}


def test_openapi_paths_and_methods_unchanged() -> None:
    # Read from the generated OpenAPI document. Recent FastAPI (0.165 in uv.lock) mounts
    # included routers lazily (`app.routes` holds opaque `_IncludedRouter`
    # entries, not `APIRoute`s), so the public schema is the stable source.
    # Every endpoint is in the schema (none sets `include_in_schema=False`).
    schema_paths = main_module.app.openapi()["paths"]
    assert switch_paths(schema_paths) == EXPECTED_PATHS


def test_openapi_document_lists_the_same_paths(client: TestClient) -> None:
    # New with the api/ package: typed response models make the schema
    # generate (it raised before), with the same paths and methods.
    paths = get_json(client, "/openapi.json")["paths"]
    assert switch_paths(paths) == EXPECTED_PATHS


def test_lifespan_starts_subscription_and_closes_tibber(
    settings_dir: Path,
    fake_tibber: FakeTibber,
    offset: PropertyMock,
    fresh_app_state: None,
) -> None:
    with TestClient(main_module.app) as test_client:
        test_client.get("/")
        assert isinstance(fake_tibber.instance, TibberRealtimeConnection)
        fake_tibber.close.assert_not_awaited()
    fake_tibber.close.assert_awaited_once()


def test_legacy_entrypoint_exports_app() -> None:
    from uvicorn.importer import import_from_string

    assert isinstance(main_module.app, FastAPI)
    assert import_from_string("price_driven_switch.__main__:app") is main_module.app
