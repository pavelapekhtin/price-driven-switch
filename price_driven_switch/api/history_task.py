"""The consumption-history background task the API lifespan runs (PDS-039)."""

import asyncio
from collections.abc import Callable
from typing import Any

from loguru import logger

from price_driven_switch.api.state import AppState
from price_driven_switch.backend.consumption import ConsumptionClient
from price_driven_switch.backend.history_recorder import (
    TICK_SECONDS,
    HistoryRunner,
    utc_now,
)
from price_driven_switch.backend.history_store import HistoryStore

SettingsLoader = Callable[[], dict[str, Any]]


async def run_history(
    state: AppState,
    runner: HistoryRunner,
    load_settings: SettingsLoader,
    interval: float = TICK_SECONDS,
) -> None:
    """Tick forever; one failing tick (bad settings file, disk) is logged only."""
    while True:
        try:
            await runner.tick(utc_now(), load_settings(), state.tibber)
        except Exception as error:
            logger.warning(f"[HISTORY] tick failed: {type(error).__name__}: {error}")
        await asyncio.sleep(interval)


def start_history(state: AppState, load_settings: SettingsLoader) -> HistoryRunner:
    runner = HistoryRunner(
        HistoryStore(),
        ConsumptionClient(),
        started_at=utc_now(),
        recorder=state.history,
    )
    state.history_task = asyncio.create_task(run_history(state, runner, load_settings))
    return runner


async def stop_history(
    state: AppState, runner: HistoryRunner, load_settings: SettingsLoader
) -> None:
    """Cancel the task and write the running hour, so a restart merges into it."""
    task = state.history_task
    if task is not None and not task.done():
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
    try:
        runner.flush_all(load_settings())
    except Exception as error:
        logger.warning(f"[HISTORY] final flush failed: {type(error).__name__}")
