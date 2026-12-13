from fastapi import APIRouter

from price_driven_switch.api import capacity_services
from price_driven_switch.api.capacity_schemas import CapacityResponse
from price_driven_switch.api.dependencies import AppStateDep, SettingsDep

router = APIRouter()


@router.get("/capacity")
async def capacity(settings: SettingsDep, state: AppStateDep) -> CapacityResponse:
    """Month-to-date capacity peaks, step, headroom and step prices (PDS-050).

    Read-only: reads config/history.sqlite3 and the running hour's realtime
    samples in memory; never calls Tibber, never writes.
    """
    return capacity_services.build_capacity(settings, state.history)
