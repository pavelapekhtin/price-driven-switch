import asyncio
import threading
from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd
from loguru import logger

from price_driven_switch.backend.history_recorder import HourRecorder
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
    # Consumption history (PDS-039): decisions collected per hour, written to
    # config/history.sqlite3 by the background task the lifespan starts.
    history: HourRecorder = field(default_factory=HourRecorder)
    history_task: asyncio.Task | None = None

    def start_realtime(self) -> None:
        """Open a realtime subscription with the stored token (needs a loop)."""
        self.tibber = TibberRealtimeConnection()
        self.task = asyncio.create_task(self.tibber.subscribe_to_realtime_data())

    async def restart_realtime(self) -> None:
        """Replace the subscription, e.g. after the token changed.

        A failing close of the old connection is logged, not raised: the new
        token is already stored and the new subscription must still start.
        """
        old, old_task = self.tibber, self.task
        if old_task is not None and not old_task.done():
            old_task.cancel()
        if old is not None:
            try:
                await old.close()
            except Exception as error:
                logger.warning(f"Closing the old Tibber subscription failed: {error}")
        self.start_realtime()
        logger.info("Restarted the Tibber realtime subscription")
