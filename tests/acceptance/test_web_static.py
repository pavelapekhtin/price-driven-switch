"""FastAPI serves the built web/ app (PDS-081) without shadowing the API.

A tiny fixture build (tests/fixtures/web_dist) stands in for `npm run build`;
the app finds it through PDS_WEB_DIST. The lifespan is not started, so no
Tibber connection is made.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from price_driven_switch.api.dependencies import get_settings, get_tibber
from price_driven_switch.api.main import create_app
from price_driven_switch.api.web_app import WEB_DIST_ENV

pytestmark = pytest.mark.integration

FIXTURE_DIST = Path(__file__).parents[1] / "fixtures" / "web_dist"
INDEX_MARKER = "PDS fixture build"
HTML = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}


@pytest.fixture
def web_app(monkeypatch: pytest.MonkeyPatch) -> Iterator[FastAPI]:
    monkeypatch.setenv(WEB_DIST_ENV, str(FIXTURE_DIST))
    app = create_app()
    yield app
    app.dependency_overrides.clear()


@pytest.fixture
def client(web_app: FastAPI) -> TestClient:
    return TestClient(web_app)


def test_root_serves_index_to_a_browser(client: TestClient) -> None:
    response = client.get("/", headers=HTML)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert INDEX_MARKER in response.text


def test_root_keeps_the_json_payload_for_api_clients(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["message"] == "Price-Driven Switch API"


def test_unknown_path_falls_back_to_index(client: TestClient) -> None:
    response = client.get("/settings/whatever", headers=HTML)

    assert response.status_code == 200
    assert INDEX_MARKER in response.text


def test_built_asset_is_served(client: TestClient) -> None:
    response = client.get("/assets/index-fixture.js")

    assert response.status_code == 200
    assert "pds fixture build" in response.text


def test_path_traversal_does_not_escape_the_build(client: TestClient) -> None:
    response = client.get("/assets/..%2F..%2Fsettings_test.toml", headers=HTML)

    assert "MaxPower" not in response.text


@pytest.mark.parametrize(
    "path", ["/api/nope", "/api/ui/nope", "/api/ui/settings/nope/deeper"]
)
def test_unknown_api_paths_stay_404(client: TestClient, path: str) -> None:
    response = client.get(path, headers=HTML)

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_openapi_and_docs_are_not_shadowed(client: TestClient) -> None:
    schema = client.get("/openapi.json", headers=HTML)
    docs = client.get("/docs", headers=HTML)
    redoc = client.get("/redoc", headers=HTML)

    assert schema.status_code == 200
    assert "paths" in schema.json()
    assert INDEX_MARKER not in docs.text and "swagger" in docs.text.lower()
    assert INDEX_MARKER not in redoc.text and "redoc" in redoc.text.lower()


def test_static_routes_stay_out_of_the_openapi_schema(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]

    assert not any("{" in p and "path" in p for p in paths)
    assert "/{full_path}" not in paths


def test_on_off_states_are_not_shadowed(
    web_app: FastAPI, client: TestClient, settings_dict_fixture, price_offset
) -> None:
    web_app.dependency_overrides[get_settings] = lambda: settings_dict_fixture
    web_app.dependency_overrides[get_tibber] = lambda: None

    response = client.get("/api/", headers=HTML)

    assert response.status_code == 200
    assert set(response.json()) == {"Boiler 1", "Boiler 2", "Floor"}


def test_without_a_build_nothing_is_served(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(WEB_DIST_ENV, str(tmp_path / "missing"))
    client = TestClient(create_app())

    assert client.get("/", headers=HTML).json()["message"] == (
        "Price-Driven Switch API"
    )
    assert client.get("/settings", headers=HTML).status_code == 404


def test_root_varies_on_accept_for_json_and_html(client: TestClient) -> None:
    assert "accept" in client.get("/").headers["vary"].lower()
    assert "accept" in client.get("/", headers=HTML).headers["vary"].lower()
