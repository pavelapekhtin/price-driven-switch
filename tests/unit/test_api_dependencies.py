import shutil
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from price_driven_switch.api.dependencies import get_settings
from price_driven_switch.api.main import create_app
from price_driven_switch.backend.tibber_connection import TibberRealtimeConnection

pytestmark = pytest.mark.unit

FIXTURE_SETTINGS = Path(__file__).parents[1] / "fixtures" / "settings_test.toml"


def test_get_settings_dependency_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_dir = tmp_path / "price_driven_switch" / "config"
    config_dir.mkdir(parents=True)
    shutil.copy(FIXTURE_SETTINGS, config_dir / "settings.toml")
    monkeypatch.chdir(tmp_path)

    # The real dependency reads SETTINGS_PATH relative to the working directory.
    assert list(get_settings()["Appliances"]) == ["Boiler 1", "Boiler 2", "Floor"]

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: {
        "Appliances": {"Hot Tub": {"Setpoint": 1, "Power": 2.0, "Priority": 1}},
        "Settings": {"MaxPower": 5.0},
    }
    with (
        patch.object(TibberRealtimeConnection, "subscribe_to_realtime_data"),
        patch.object(TibberRealtimeConnection, "close", AsyncMock()),
    ):
        response = TestClient(app).get("/appliances")
    assert response.status_code == 200
    assert response.json() == {"appliances": ["Hot_Tub"]}
