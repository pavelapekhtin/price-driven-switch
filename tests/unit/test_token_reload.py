"""A replaced Tibber token takes effect without a restart (PDS-066).

Nothing here talks to Tibber: connections are only constructed, and the
realtime subscription and close are mocked.
"""

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from price_driven_switch.api.state import AppState
from price_driven_switch.backend.price_file import PriceFile
from price_driven_switch.backend.tibber_connection import (
    TibberConnection,
    TibberRealtimeConnection,
)

pytestmark = pytest.mark.unit


def test_price_connection_reads_the_current_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = TibberConnection()
    monkeypatch.setenv("TIBBER_TOKEN", "first")
    assert connection.api_token == "first"
    monkeypatch.setenv("TIBBER_TOKEN", "second")
    assert connection.api_token == "second"


def test_price_connection_keeps_an_explicit_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TIBBER_TOKEN", "stored")
    assert TibberConnection("candidate").api_token == "candidate"


def test_price_file_default_connection_follows_the_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TIBBER_TOKEN", "first")
    price_file = PriceFile()
    monkeypatch.setenv("TIBBER_TOKEN", "second")
    assert price_file.tibber_connection.api_token == "second"


def test_realtime_connection_takes_the_token_at_construction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TIBBER_TOKEN", "current")
    assert TibberRealtimeConnection().api_token == "current"


def test_restart_realtime_replaces_the_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[TibberRealtimeConnection] = []

    async def fake_subscribe(self: TibberRealtimeConnection) -> None:
        started.append(self)

    close = AsyncMock()

    async def scenario() -> AppState:
        monkeypatch.setenv("TIBBER_TOKEN", "old")
        state = AppState()
        state.start_realtime()
        await asyncio.sleep(0)
        monkeypatch.setenv("TIBBER_TOKEN", "new")
        await state.restart_realtime()
        await asyncio.sleep(0)
        return state

    with (
        patch.object(
            TibberRealtimeConnection, "subscribe_to_realtime_data", fake_subscribe
        ),
        patch.object(TibberRealtimeConnection, "close", close),
    ):
        state = asyncio.run(scenario())

    assert [connection.api_token for connection in started] == ["old", "new"]
    assert state.tibber is started[1]
    close.assert_awaited_once()


def test_restart_realtime_survives_a_failing_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_subscribe(self: TibberRealtimeConnection) -> None:
        return None

    async def scenario() -> AppState:
        monkeypatch.setenv("TIBBER_TOKEN", "old")
        state = AppState()
        state.start_realtime()
        monkeypatch.setenv("TIBBER_TOKEN", "new")
        await state.restart_realtime()
        return state

    with (
        patch.object(
            TibberRealtimeConnection, "subscribe_to_realtime_data", fake_subscribe
        ),
        patch.object(
            TibberRealtimeConnection,
            "close",
            AsyncMock(side_effect=ConnectionError("gone")),
        ),
    ):
        state = asyncio.run(scenario())

    assert state.tibber is not None
    assert state.tibber.api_token == "new"
