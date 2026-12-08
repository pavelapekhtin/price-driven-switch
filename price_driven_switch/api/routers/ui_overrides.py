"""Manual hour overrides per appliance (PDS-052), stored in config/overrides.json.

An hour is its position in the day's price list (the clock hour except on DST
days). Overrides replace the mode's value for that hour; power limiting still
runs after them and can hold a forced-on appliance off.
"""

from collections.abc import Callable
from typing import TypeVar

from fastapi import APIRouter, HTTPException

from price_driven_switch.api import ui_services
from price_driven_switch.api.dependencies import SettingsDep
from price_driven_switch.api.ui_schemas import (
    ApplianceOverrides,
    Day,
    OverrideRequest,
)

router = APIRouter(prefix="/overrides")

T = TypeVar("T")


def _call(call: Callable[[], T]) -> T:
    try:
        return call()
    except ui_services.SettingsConflictError as error:
        raise HTTPException(error.status_code, error.detail) from error


@router.get("/{name}")
async def read_overrides(name: str, settings: SettingsDep) -> ApplianceOverrides:
    """The appliance's forced hours for today and tomorrow."""
    return _call(lambda: ui_services.appliance_overrides(settings, name))


@router.put("/{name}/{day}/{hour}")
async def set_override(
    name: str, day: Day, hour: int, request: OverrideRequest, settings: SettingsDep
) -> ApplianceOverrides:
    """Force one hour on or off, or clear it with `auto`.

    Today's current and past hours return 422. Tomorrow can be set before its
    prices are published.
    """
    return _call(lambda: ui_services.set_override(settings, name, day, hour, request))


@router.delete("/{name}/{day}")
async def clear_overrides(
    name: str, day: Day, settings: SettingsDep
) -> ApplianceOverrides:
    """Clear the appliance's forced hours for the day.

    Today's current and past hours are kept, as they cannot be changed.
    """
    return _call(lambda: ui_services.clear_overrides(settings, name, day))
