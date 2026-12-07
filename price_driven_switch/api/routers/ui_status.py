from fastapi import APIRouter

from price_driven_switch.api import ui_services
from price_driven_switch.api.dependencies import AppStateDep, SettingsDep, TibberDep
from price_driven_switch.api.ui_schemas import StatusResponse

router = APIRouter()


@router.get("/status")
async def status(
    settings: SettingsDep, state: AppStateDep, tibber: TibberDep
) -> StatusResponse:
    """Connections, live power and budget, last decision and limiting event.

    Reads only the price cache and in-process state; it never calls Tibber.
    """
    return ui_services.build_status(settings, state, tibber)
