"""Settings endpoints for capacity protection and history recording (PDS-103).

Boundaries mocked: the settings file (temporary working directory), the clock
(`ui_services.now`). The lifespan does not run, so nothing calls Tibber.
"""

from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
import toml
from fastapi.testclient import TestClient

import price_driven_switch.__main__ as main_module
from price_driven_switch.api import ui_services

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 13, 14, 0)
SECRET = "secret-token-value-that-must-never-leak"
SETTINGS_PATH = Path("price_driven_switch/config/settings.toml")

GRID_PERIOD = {
    "ValidFrom": "2026-01-01",
    "NightStart": 20,
    "NightEnd": 8,
    "JanMar": {"Day": 60.0, "Night": 30.0},
    "AprDec": {"Day": 60.0, "Night": 30.0},
}


def steps(*bounds: float | None) -> list[dict[str, Any]]:
    return [
        {"PricePerMonth": 100.0 * (i + 1)}
        | ({} if bound is None else {"UpToKw": bound})
        for i, bound in enumerate(bounds)
    ]


def settings(capacity: dict[str, Any] | None = None, **extra: Any) -> dict:
    section: dict[str, Any] = {
        "MaxPower": 5.0,
        "Timezone": "Europe/Oslo",
        "IncludeGridRent": True,
        "GridRent": {
            "JanMar": {"Day": 50.0, "Night": 40.0},
            "AprDec": {"Day": 55.0, "Night": 45.0},
            "Periods": [GRID_PERIOD],
        },
        **extra,
    }
    if capacity is not None:
        section["Capacity"] = capacity
    return {
        "Appliances": {"Boiler": {"Setpoint": 0.5, "Power": 1.5, "Priority": 1}},
        "Settings": section,
    }


def write(data: dict) -> None:
    with open(SETTINGS_PATH, "w", encoding="utf-8") as file:
        toml.dump(data, file)


def saved() -> dict:
    with open(SETTINGS_PATH, encoding="utf-8") as file:
        return toml.load(file)


@pytest.fixture
def client(settings_cwd: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("TIBBER_TOKEN", SECRET)
    monkeypatch.setattr(ui_services, "now", lambda: NOW)
    monkeypatch.setattr(main_module.app.state, "pds", None, raising=False)
    write(settings())
    # No `with`: the lifespan (Tibber, history task) does not run.
    return TestClient(main_module.app)


# Read --------------------------------------------------------------------------


def test_settings_read_defaults(client: TestClient) -> None:
    body = client.get("/api/ui/settings").json()
    # Without Settings.Capacity the built-in BKK 2026 and 2027 tables apply.
    assert body["capacity"] == {
        "protect": False,
        "margin_kw": 1.0,
        "margin_limit_kw": 2.0,
        "tariff_valid_from": "2026-01-01",
        "next_tariff_from": "2027-01-01",
    }
    assert body["history"] == {"recording": True, "retention_months": 13}


def test_settings_read_without_a_tariff(client: TestClient) -> None:
    write(settings({"Periods": []}))
    body = client.get("/api/ui/settings").json()
    assert body["capacity"] == {
        "protect": False,
        "margin_kw": 1.0,
        "margin_limit_kw": None,
        "tariff_valid_from": None,
        "next_tariff_from": None,
    }


def test_settings_read_keeps_a_stored_retention_above_the_ui_range(
    client: TestClient,
) -> None:
    write(settings(HistoryRetentionMonths=60, HistoryRecording=False))
    body = client.get("/api/ui/settings").json()
    assert body["history"] == {"recording": False, "retention_months": 60}


# Capacity ----------------------------------------------------------------------


def test_capacity_write(client: TestClient) -> None:
    response = client.put(
        "/api/ui/settings/capacity", json={"protect": True, "margin_kw": 1.5}
    )
    assert response.status_code == 200, response.text
    assert response.json()["protect"] is True
    assert response.json()["margin_kw"] == 1.5
    capacity = saved()["Settings"]["Capacity"]
    assert capacity == {"ProtectCapacityStep": True, "MarginKw": 1.5}
    assert client.get("/api/ui/settings").json()["capacity"]["margin_kw"] == 1.5


def test_capacity_write_keeps_tariff_and_grid_rent_periods(
    client: TestClient,
) -> None:
    periods = [
        {"ValidFrom": date(2026, 1, 1), "Peaks": 3, "Steps": steps(3, 6, None)},
        {"ValidFrom": date(2027, 1, 1), "Peaks": 2, "Steps": steps(4, None)},
    ]
    write(settings({"ProtectCapacityStep": False, "MarginKw": 1.0, "Periods": periods}))
    before = saved()
    response = client.put(
        "/api/ui/settings/capacity", json={"protect": True, "margin_kw": 2.5}
    )
    assert response.status_code == 200, response.text
    assert response.json()["margin_limit_kw"] == 3.0
    after = saved()
    assert after["Settings"]["Capacity"]["Periods"] == periods
    assert after["Settings"]["GridRent"] == before["Settings"]["GridRent"]
    assert after["Settings"]["Capacity"]["MarginKw"] == 2.5


@pytest.mark.parametrize(
    "body",
    [
        {"protect": True, "margin_kw": -0.5},
        {"protect": True, "margin_kw": 5.5},
        # At or above the lowest step bound (2 kW in the BKK tables) the soft
        # cap would be 0 for the lowest step (PDS-101).
        {"protect": True, "margin_kw": 2.0},
        {"protect": False, "margin_kw": 3.0},
        {"protect": "yes please", "margin_kw": 1.0},
    ],
)
def test_capacity_write_is_validated(client: TestClient, body: dict) -> None:
    before = SETTINGS_PATH.read_text(encoding="utf-8")
    assert client.put("/api/ui/settings/capacity", json=body).status_code == 422
    assert SETTINGS_PATH.read_text(encoding="utf-8") == before


def test_capacity_margin_limit_uses_the_lowest_bound_of_any_period(
    client: TestClient,
) -> None:
    periods = [
        {"ValidFrom": date(2026, 1, 1), "Steps": steps(6, None)},
        {"ValidFrom": date(2027, 1, 1), "Steps": steps(4, None)},
    ]
    write(settings({"Periods": periods}))

    def status(margin: float) -> int:
        body = {"protect": True, "margin_kw": margin}
        return client.put("/api/ui/settings/capacity", json=body).status_code

    assert client.get("/api/ui/settings").json()["capacity"]["margin_limit_kw"] == 4.0
    assert status(4.0) == 422
    assert status(3.5) == 200


def test_capacity_margin_up_to_5_kw_without_a_tariff(client: TestClient) -> None:
    write(settings({"Periods": []}))
    response = client.put(
        "/api/ui/settings/capacity", json={"protect": True, "margin_kw": 5.0}
    )
    assert response.status_code == 200, response.text


# History -----------------------------------------------------------------------


def test_history_write(client: TestClient) -> None:
    body = {"recording": False, "retention_months": 24}
    response = client.put("/api/ui/settings/history", json=body)
    assert response.status_code == 200, response.text
    assert response.json() == body
    section = saved()["Settings"]
    assert (section["HistoryRecording"], section["HistoryRetentionMonths"]) == (
        False,
        24,
    )
    assert client.get("/api/ui/settings").json()["history"] == body


@pytest.mark.parametrize(
    "body",
    [
        {"recording": True, "retention_months": 0},
        {"recording": True, "retention_months": 37},
        {"recording": True, "retention_months": 1.5},
    ],
)
def test_history_write_is_validated(client: TestClient, body: dict) -> None:
    before = SETTINGS_PATH.read_text(encoding="utf-8")
    assert client.put("/api/ui/settings/history", json=body).status_code == 422
    assert SETTINGS_PATH.read_text(encoding="utf-8") == before


# Both --------------------------------------------------------------------------


def test_no_op_writes_leave_the_settings_unchanged(client: TestClient) -> None:
    write(
        settings(
            {"ProtectCapacityStep": True, "MarginKw": 0.5},
            HistoryRecording=True,
            HistoryRetentionMonths=13,
        )
    )
    before = saved()
    assert client.put(
        "/api/ui/settings/capacity", json={"protect": True, "margin_kw": 0.5}
    ).is_success
    assert client.put(
        "/api/ui/settings/history", json={"recording": True, "retention_months": 13}
    ).is_success
    assert saved() == before


def test_token_never_returned(client: TestClient) -> None:
    bodies = [
        client.put(
            "/api/ui/settings/capacity", json={"protect": True, "margin_kw": 1.0}
        ).text,
        client.put(
            "/api/ui/settings/history", json={"recording": True, "retention_months": 6}
        ).text,
        client.put(
            "/api/ui/settings/capacity", json={"protect": True, "margin_kw": 9}
        ).text,
        client.get("/api/ui/settings").text,
    ]
    for body in bodies:
        assert SECRET not in body
