from typing import Annotated, Any

from fastapi import Depends, Request

from price_driven_switch.api.state import AppState
from price_driven_switch.backend.configuration import load_settings_file
from price_driven_switch.backend.tibber_connection import TibberRealtimeConnection

SETTINGS_PATH = "price_driven_switch/config/settings.toml"


def get_settings() -> dict[str, Any]:
    """Settings as currently on disk; re-read on every request."""
    return load_settings_file(SETTINGS_PATH)


def get_app_state(request: Request) -> AppState:
    """The process-wide AppState; created empty when the lifespan did not run."""
    state = getattr(request.app.state, "pds", None)
    if state is None:
        state = AppState()
        request.app.state.pds = state
    return state


def get_tibber(
    state: Annotated[AppState, Depends(get_app_state)],
) -> TibberRealtimeConnection | None:
    return state.tibber


SettingsDep = Annotated[dict[str, Any], Depends(get_settings)]
AppStateDep = Annotated[AppState, Depends(get_app_state)]
TibberDep = Annotated[TibberRealtimeConnection | None, Depends(get_tibber)]
