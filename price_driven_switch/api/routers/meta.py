from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse

from price_driven_switch.api.dependencies import TibberDep
from price_driven_switch.api.schemas import RootInfo, SubscriptionInfo
from price_driven_switch.api.web_app import index_file, wants_html

router = APIRouter()


@router.get("/", response_model=RootInfo)
async def root(request: Request, response: Response) -> RootInfo | FileResponse:
    """Root endpoint providing API information.

    A browser (Accept: text/html) gets the built web UI instead, when the
    image ships one; API clients keep the JSON payload.
    """
    # The body depends on Accept, so caches must key on it.
    response.headers["Vary"] = "Accept"
    index = index_file(request.app)
    if index is not None and wants_html(request):
        return FileResponse(index, headers={"Vary": "Accept"})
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
