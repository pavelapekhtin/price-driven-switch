import asyncio
import threading
from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd

from price_driven_switch.backend.tibber_connection import TibberRealtimeConnection


def empty_switch_states() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Appliance": [],
            "Power": [],
            "Priority": [],
            "on": [],
        }
    )


@dataclass
class LimitingEvent:
    """The latest decision where power limiting kept price-on appliances off."""

    at: datetime
    power_w: int
    budget_kw: float
    held_off: list[str]


@dataclass
class AppState:
    """Per-process API state, stored on `app.state.pds` by the lifespan."""

    tibber: TibberRealtimeConnection | None = None
    task: asyncio.Task | None = None
    # TODO: ensure its empty at startup and add logic int the power_limit to use
    # power based then
    previous_switch_states: pd.DataFrame = field(default_factory=empty_switch_states)
    last_price_offset: float = 0.5  # Cache for price offset used in logging
    # Serialises read-limit-replace of previous_switch_states across concurrent
    # requests. A threading lock (not asyncio) because limit_and_record is sync
    # and never awaits while holding it.
    switch_states_lock: threading.Lock = field(default_factory=threading.Lock)
    # Shown on the UI status screen (/api/ui/status).
    last_decision_at: datetime | None = None
    last_limiting_event: LimitingEvent | None = None
