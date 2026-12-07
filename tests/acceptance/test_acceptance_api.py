import pytest
from fastapi.testclient import TestClient

from price_driven_switch.api.dependencies import get_settings, get_tibber
from price_driven_switch.api.main import app
from price_driven_switch.backend.tibber_connection import TibberRealtimeConnection

client = TestClient(app)

test_cases = [
    {
        "power_limit": 2,
        "power_reading": 2100,
        "expected": {"Boiler 1": 1, "Boiler 2": 1, "Floor": 0},
    },
    {
        "power_limit": 2,
        "power_reading": 9100,
        "expected": {"Boiler 1": 0, "Boiler 2": 0, "Floor": 0},
    },
]

BOILER_1_ONLY = {
    "Appliances": {"Boiler 1": {"Power": 1.5, "Priority": 1, "Setpoint": 0.3}},
    "Settings": {"MaxPower": 5.0},
}


@pytest.mark.parametrize("test_case", test_cases)
@pytest.mark.asyncio
@pytest.mark.integration
async def test_switch_states(
    test_case, settings_dict_fixture, tibber_test_token, api_overrides, price_offset
):
    test_tibber_instance = TibberRealtimeConnection(tibber_test_token)
    test_tibber_instance.power_reading = test_case["power_reading"]
    settings = {
        **settings_dict_fixture,
        "Settings": {
            **settings_dict_fixture["Settings"],
            "MaxPower": test_case["power_limit"],
        },
    }
    api_overrides[get_tibber] = lambda: test_tibber_instance
    api_overrides[get_settings] = lambda: settings

    response = client.get("/api/")

    # Assertions
    assert response.status_code == 200
    assert response.json() == test_case["expected"]


@pytest.mark.asyncio
async def test_appliance_list_endpoint(api_overrides):
    """Test that /appliances returns URL-safe names with underscores."""
    api_overrides[get_settings] = lambda: {
        "Appliances": {"Boiler 1": {}, "Boiler 2": {}, "Bathroom Floor": {}}
    }
    response = client.get("/appliances")

    assert response.status_code == 200
    expected_appliances = ["Boiler_1", "Boiler_2", "Bathroom_Floor"]
    assert response.json() == {"appliances": expected_appliances}


@pytest.mark.asyncio
async def test_individual_appliance_endpoint(api_overrides, price_offset):
    """Test individual appliance endpoint with underscore format."""
    test_tibber_instance = TibberRealtimeConnection()
    test_tibber_instance.power_reading = 1000
    api_overrides[get_tibber] = lambda: test_tibber_instance
    api_overrides[get_settings] = lambda: BOILER_1_ONLY

    # Test underscore format endpoint
    response = client.get("/appliance/Boiler_1")

    assert response.status_code == 200
    assert response.json() in [0, 1]  # Should return either 0 or 1


@pytest.mark.asyncio
async def test_individual_appliance_previous_endpoint(api_overrides, price_offset):
    """Test individual appliance previous state endpoint with underscore format."""
    api_overrides[get_settings] = lambda: BOILER_1_ONLY

    # Test underscore format endpoint for previous state
    response = client.get("/appliance/Boiler_1/previous")

    assert response.status_code == 200
    assert response.json() in [0, 1]  # Should return either 0 or 1


@pytest.mark.asyncio
async def test_nonexistent_appliance_error(api_overrides, price_offset):
    """Test 404 error for non-existent appliance."""
    api_overrides[get_settings] = lambda: BOILER_1_ONLY

    response = client.get("/appliance/NonExistent_Appliance")

    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


@pytest.mark.asyncio
async def test_root_endpoint():
    """Test that root endpoint provides API information."""
    response = client.get("/")

    assert response.status_code == 200
    data = response.json()
    assert "message" in data
    assert "endpoints" in data
    assert data["endpoints"]["all_states"] == "/api/"
    assert data["endpoints"]["appliances"] == "/appliances"
