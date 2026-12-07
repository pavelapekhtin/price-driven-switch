from fastapi import APIRouter

from price_driven_switch.api.dependencies import TibberDep
from price_driven_switch.api.schemas import RootInfo, SubscriptionInfo

router = APIRouter()


@router.get("/")
async def root() -> RootInfo:
    """Root endpoint providing API information."""
    return RootInfo(
        message="Price-Driven Switch API",
        endpoints={
            "all_states": "/api/",
            "appliances": "/appliances",
            "individual": "/appliance/{name}",
            "subscription": "/subscription_info",
        },
    )


@router.get("/subscription_info")
async def subscription_info(tibber: TibberDep) -> SubscriptionInfo:
    if tibber:
        return SubscriptionInfo(
            power_reading=tibber.power_reading,
            subscription_status=tibber.subscription_status,
        )
    return SubscriptionInfo(power_reading=0, subscription_status="Not connected")
