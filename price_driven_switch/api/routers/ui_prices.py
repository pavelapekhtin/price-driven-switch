from fastapi import APIRouter

from price_driven_switch.api import ui_services
from price_driven_switch.api.dependencies import SettingsDep
from price_driven_switch.api.ui_schemas import Day, PricesResponse

router = APIRouter()


@router.get("/prices")
async def prices(settings: SettingsDep, day: Day = "today") -> PricesResponse:
    """Per-hour energy, grid rent and total for today or tomorrow, in øre/kWh."""
    fetched_at, api_dict = await ui_services.load_price_snapshot()
    return ui_services.build_prices(api_dict, fetched_at, settings, day)
