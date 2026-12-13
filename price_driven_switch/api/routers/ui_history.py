from typing import Annotated

from fastapi import APIRouter, Query

from price_driven_switch.api import history_services
from price_driven_switch.api.dependencies import SettingsDep
from price_driven_switch.api.history_schemas import (
    HistoryPeaks,
    HistoryProfile,
    HistorySeries,
    HistoryStatus,
)

router = APIRouter(prefix="/history")


@router.get("/status")
async def status(settings: SettingsDep) -> HistoryStatus:
    """Whether recording is on, retention, and what the store holds.

    Read-only: reads config/history.sqlite3, never calls Tibber.
    """
    return history_services.build_status(settings)


@router.get("/profile")
async def profile(
    settings: SettingsDep,
    series: HistorySeries = "whole",
    days: Annotated[int, Query(ge=1, le=800)] = 90,
) -> HistoryProfile:
    """Typical and peak kW per local weekday and hour over the last `days`."""
    return history_services.build_profile(settings, series, days)


@router.get("/peaks")
async def peaks(
    settings: SettingsDep,
    months: Annotated[int, Query(ge=1, le=36)] = 13,
    top: Annotated[int, Query(ge=1, le=10)] = 3,
) -> HistoryPeaks:
    """Per local month, the top hour of each of the `top` highest days."""
    return history_services.build_peaks(settings, months, top)
