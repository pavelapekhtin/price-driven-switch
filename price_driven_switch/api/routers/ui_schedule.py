from fastapi import APIRouter

from price_driven_switch.api import ui_services
from price_driven_switch.api.dependencies import AppStateDep, SettingsDep
from price_driven_switch.api.ui_schemas import Day, ScheduleResponse

router = APIRouter()


@router.get("/schedule")
async def schedule(
    settings: SettingsDep, state: AppStateDep, day: Day = "today"
) -> ScheduleResponse:
    """Per-appliance on/off per hour; for today also the current state and reason.

    Computed on every request from the cached prices; it does not run or record
    a switch decision.
    """
    _, api_dict = await ui_services.load_price_snapshot()
    return ui_services.build_schedule(api_dict, settings, day, state)
