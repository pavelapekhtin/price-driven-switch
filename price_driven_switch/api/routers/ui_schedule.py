from fastapi import APIRouter

from price_driven_switch.api import ui_services
from price_driven_switch.api.dependencies import AppStateDep, SettingsDep
from price_driven_switch.api.ui_schemas import (
    Day,
    PreviewRequest,
    PreviewResponse,
    ScheduleResponse,
)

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


@router.post("/schedule/preview")
async def preview(request: PreviewRequest, settings: SettingsDep) -> PreviewResponse:
    """On/off per hour and summary numbers for draft appliance settings.

    Uses the server's scheduler and the day's cached prices. Saves nothing.
    """
    _, api_dict = await ui_services.load_price_snapshot()
    return ui_services.build_preview(api_dict, settings, request)
