from fastapi import APIRouter

from price_driven_switch.api import services
from price_driven_switch.api.dependencies import AppStateDep, SettingsDep, TibberDep

router = APIRouter()


@router.get("/api/")
async def switch_states(
    settings: SettingsDep, state: AppStateDep, tibber: TibberDep
) -> dict[str, int]:
    price_states = await services.price_only_switch_states(settings, state)
    limited_states = services.limit_and_record(
        price_states, settings, state, tibber, log_start=True
    )
    return services.create_on_status_dict(limited_states)


@router.get("/previous_setpoints")
async def previous_setpoints(
    settings: SettingsDep, state: AppStateDep
) -> dict[str, int]:
    return services.create_on_status_dict(
        await services.price_only_switch_states(settings, state)
    )
