from typing import Annotated

from fastapi import APIRouter, Path

from price_driven_switch.api import services
from price_driven_switch.api.dependencies import AppStateDep, SettingsDep, TibberDep
from price_driven_switch.api.schemas import ApplianceList

router = APIRouter()

ApplianceName = Annotated[str, Path(description="URL-safe name of the appliance")]


@router.get("/appliances")
async def list_appliances(settings: SettingsDep) -> ApplianceList:
    """List all available appliances with URL-safe names."""
    url_safe_names = [
        services.appliance_name_to_url_safe(name)
        for name in services.appliance_names(settings)
    ]
    return ApplianceList(appliances=url_safe_names)


@router.get("/appliance/{appliance_name}")
async def get_appliance_state(
    appliance_name: ApplianceName,
    settings: SettingsDep,
    state: AppStateDep,
    tibber: TibberDep,
) -> int:
    """Get on/off state for a specific appliance by URL-safe name."""
    actual_appliance_name = services.url_safe_to_appliance_name(appliance_name)
    price_states = await services.price_only_switch_states(settings, state)
    # Records the limited states even when the appliance turns out unknown (404).
    limited_states = services.limit_and_record(
        price_states, settings, state, tibber, log_start=False
    )
    return services.get_individual_appliance_state(
        actual_appliance_name, limited_states
    )


@router.get("/appliance/{appliance_name}/previous")
async def get_appliance_previous_state(
    appliance_name: ApplianceName, settings: SettingsDep, state: AppStateDep
) -> int:
    """Get previous price-only on/off state for a specific appliance by URL-safe name."""
    actual_appliance_name = services.url_safe_to_appliance_name(appliance_name)
    price_states = await services.price_only_switch_states(settings, state)
    return services.get_individual_appliance_state(actual_appliance_name, price_states)
