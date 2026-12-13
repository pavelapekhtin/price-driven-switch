from collections.abc import Callable
from typing import TypeVar

from fastapi import APIRouter, HTTPException, Response

from price_driven_switch.api import ui_services
from price_driven_switch.api.dependencies import AppStateDep, SettingsDep
from price_driven_switch.api.ui_schemas import (
    ApplianceSettings,
    CapacitySettings,
    CapacityUpdate,
    GridRentSettings,
    HistorySettings,
    HistoryUpdate,
    PowerLimitSettings,
    PriceSettings,
    SettingsResponse,
    StaggerSettings,
    TokenCheckRequest,
    TokenCheckResult,
    TokenReplaceRequest,
    TokenReplaceResult,
)

router = APIRouter(prefix="/settings")

T = TypeVar("T")


def _write(call: Callable[[], T]) -> T:
    """Run a settings write, mapping clashes and invalid settings to HTTP errors."""
    try:
        return call()
    except ui_services.SettingsConflictError as error:
        raise HTTPException(error.status_code, error.detail) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.get("")
async def read_settings(settings: SettingsDep) -> SettingsResponse:
    """All settings the UI edits. The Tibber token is never included."""
    return ui_services.settings_out(settings)


@router.get("/appliances")
async def list_appliances(settings: SettingsDep) -> list[ApplianceSettings]:
    return ui_services.settings_out(settings).appliances


@router.post("/appliances", status_code=201)
async def add_appliance(appliance: ApplianceSettings) -> ApplianceSettings:
    return _write(lambda: ui_services.add_appliance(appliance))


@router.put("/appliances/{name}")
async def edit_appliance(name: str, appliance: ApplianceSettings) -> ApplianceSettings:
    """Update an appliance; a different `name` in the body renames it."""
    return _write(lambda: ui_services.edit_appliance(name, appliance))


@router.delete("/appliances/{name}", status_code=204)
async def remove_appliance(name: str) -> Response:
    _write(lambda: ui_services.remove_appliance(name))
    return Response(status_code=204)


@router.put("/power-limit")
async def set_power_limit(limit: PowerLimitSettings) -> PowerLimitSettings:
    """Enable with a budget in kW, or disable (stored as MaxPower 0).

    The budget is remembered while limiting is off and read back as budget_kw.
    """
    return _write(lambda: ui_services.set_power_limit(limit))


@router.put("/price")
async def set_price(price: PriceSettings) -> PriceSettings:
    return _write(lambda: ui_services.set_price_settings(price))


@router.put("/grid-rent")
async def set_grid_rent(grid: GridRentSettings) -> GridRentSettings:
    """Replace the base tariff and the dated tariff periods (stored sorted)."""
    return _write(lambda: ui_services.set_grid_rent(grid))


@router.put("/stagger")
async def set_stagger(stagger: StaggerSettings) -> StaggerSettings:
    """Turn joint scheduling of cheapest_hours appliances on or off (PDS-092)."""
    return _write(lambda: ui_services.set_stagger(stagger))


@router.put("/capacity")
async def set_capacity(capacity: CapacityUpdate) -> CapacitySettings:
    """Capacity-step protection on/off and its margin (PDS-103).

    The margin must stay below the lowest step bound of every tariff period;
    the tariff periods themselves are never changed here.
    """
    return _write(lambda: ui_services.set_capacity(capacity))


@router.put("/history")
async def set_history(history: HistoryUpdate) -> HistorySettings:
    """Consumption history recording on/off and its retention (PDS-103)."""
    return _write(lambda: ui_services.set_history(history))


@router.post("/tibber-token/check")
async def check_token(request: TokenCheckRequest) -> TokenCheckResult:
    """Ask Tibber whether a token (or, without one, the stored token) works."""
    return TokenCheckResult(valid=await ui_services.check_token(request.token))


@router.put("/tibber-token")
async def replace_token(
    request: TokenReplaceRequest, state: AppStateDep
) -> TokenReplaceResult:
    """Store a new token after Tibber accepts it; rejected tokens are not saved.

    Price fetches read the stored token per call; the realtime subscription is
    restarted with it, so no service restart is needed.
    """
    if not await ui_services.replace_token(request.token):
        raise HTTPException(422, "Tibber rejected the token")
    await state.restart_realtime()
    return TokenReplaceResult(token_configured=True, valid=True, restart_required=False)
