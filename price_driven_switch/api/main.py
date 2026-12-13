from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from loguru import logger

from price_driven_switch.api.dependencies import get_settings
from price_driven_switch.api.history_task import start_history, stop_history
from price_driven_switch.api.logging_setup import configure_logging
from price_driven_switch.api.routers import (
    appliances,
    meta,
    switches,
    ui_capacity,
    ui_history,
    ui_logs,
    ui_overrides,
    ui_prices,
    ui_schedule,
    ui_settings,
    ui_status,
)
from price_driven_switch.api.state import AppState
from price_driven_switch.api.web_app import mount_web, web_dist

# Endpoints for the new frontend; the on/off endpoints stay unprefixed.
UI_PREFIX = "/api/ui"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # Startup
    logger.info("Starting Tibber realtime connection initialization...")
    state = AppState()
    state.start_realtime()
    app.state.pds = state
    logger.info("Tibber realtime subscription task created successfully")
    history = start_history(state, get_settings)

    yield

    # Shutdown
    await stop_history(state, history, get_settings)
    # Gracefully close the current connection (a token replace swaps it).
    if state.tibber is not None:
        await state.tibber.close()


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(lifespan=lifespan)
    app.include_router(meta.router)
    app.include_router(switches.router)
    app.include_router(appliances.router)
    for ui_router in (
        ui_prices,
        ui_schedule,
        ui_settings,
        ui_status,
        ui_logs,
        ui_overrides,
        ui_history,
        ui_capacity,
    ):
        app.include_router(ui_router.router, prefix=UI_PREFIX, tags=["ui"])
    # Last: the built web UI and its SPA fallback must not shadow any route.
    mount_web(app, web_dist())
    return app


app = create_app()
