"""TibberRealtimeConnection against the installed pytibber, network patched out.

These pin the parts of the library API the wrapper relies on (constructor,
update_info/get_homes, rt_subscribe(callback), rt_disconnect) so a pytibber
upgrade that changes them fails here instead of on the production host.
Tibber.execute is the only network entry point used and is always mocked;
the websocket subscription itself cannot be exercised offline.
"""

from unittest.mock import AsyncMock, patch

import pytest
import tibber
from tibber.home import TibberHome

from price_driven_switch.backend.tibber_connection import TibberRealtimeConnection

HOME_ID = "00000000-0000-0000-0000-000000000001"

INFO_RESPONSE = {
    "viewer": {
        "name": "Test",
        "userId": "user",
        "websocketSubscriptionUrl": "wss://example.invalid/subscriptions",
        "homes": [
            {"id": HOME_ID, "subscriptions": [{"status": "running"}]},
        ],
    }
}


@pytest.mark.unit
@pytest.mark.asyncio
async def test_initialize_tibber_selects_the_first_active_home():
    connection = TibberRealtimeConnection("token")
    with patch.object(
        tibber.Tibber, "execute", AsyncMock(return_value=INFO_RESPONSE)
    ) as execute:
        await connection.initialize_tibber()
    try:
        execute.assert_awaited()
        assert isinstance(connection.home, TibberHome)
        assert connection.home.home_id == HOME_ID
    finally:
        await connection.close()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_subscribe_passes_the_callback_to_rt_subscribe():
    connection = TibberRealtimeConnection("token")
    with (
        patch.object(tibber.Tibber, "execute", AsyncMock(return_value=INFO_RESPONSE)),
        patch.object(TibberHome, "rt_subscribe", autospec=True) as rt_subscribe,
    ):
        await connection.subscribe_to_realtime_data()
    try:
        rt_subscribe.assert_awaited_once()
        _home, callback = rt_subscribe.await_args.args
        callback({"data": {"liveMeasurement": {"power": 1500}}})
        assert connection.power_reading == 1500
        assert connection.subscription_status is True
    finally:
        await connection.close()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_close_disconnects_an_idle_realtime_client_and_the_session():
    connection = TibberRealtimeConnection("token")
    with patch.object(tibber.Tibber, "execute", AsyncMock(return_value=INFO_RESPONSE)):
        await connection.initialize_tibber()
    await connection.close()
    assert connection.session is not None
    assert connection.session.closed
