import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from loguru import logger

from price_driven_switch.api.logging_setup import configure_logging
from price_driven_switch.api.routers import (
    appliances,
    meta,
    switches,
    ui_logs,
    ui_prices,
    ui_schedule,
    ui_settings,
    ui_status,
)
from price_driven_switch.api.state import AppState
from price_driven_switch.backend.tibber_connection import TibberRealtimeConnection

# Endpoints for the new frontend; the on/off endpoints stay unprefixed.
UI_PREFIX = "/api/ui"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # Startup
    logger.info("Starting Tibber realtime connection initialization...")
    tibber = TibberRealtimeConnection()
    task = asyncio.create_task(tibber.subscribe_to_realtime_data())
    app.state.pds = AppState(tibber=tibber, task=task)
    logger.info("Tibber realtime subscription task created successfully")

    yield

    # Shutdown
    await tibber.close()  # Gracefully close the Tibber connection


def create_app() -> FastAPI:
    configure_logging()
    app = FastAPI(lifespan=lifespan)
    app.include_router(meta.router)
    app.include_router(switches.router)
    app.include_router(appliances.router)
    for ui_router in (ui_prices, ui_schedule, ui_settings, ui_status, ui_logs):
        app.include_router(ui_router.router, prefix=UI_PREFIX, tags=["ui"])
    return app


app = create_app()
