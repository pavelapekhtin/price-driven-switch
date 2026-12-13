"""Response models for the read-only /api/ui/history endpoints (PDS-039).

Kept apart from `ui_schemas.py` so the history work does not touch the shared
settings models. Times are aware local datetimes (with the UTC offset), so the
two 02:00 hours of the autumn DST day stay distinct. Power is in kW (an hourly
kWh reading is the hour's average kW). Nothing here carries the Tibber token.
"""

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

HistorySeries = Literal["whole", "baseline"]


class HistoryStatus(BaseModel):
    recording: bool = Field(description="Settings.HistoryRecording")
    retention_months: int = Field(description="Settings.HistoryRetentionMonths")
    consumption_hours: int = Field(description="Hours of Tibber consumption stored")
    appliance_hours: int = Field(description="Appliance-hour decision rows stored")
    realtime_hours: int = Field(description="Hours with realtime power summaries")
    first_hour: dt.datetime | None = Field(description="Oldest consumption hour")
    last_hour: dt.datetime | None = Field(description="Newest consumption hour")
    last_sync_at: dt.datetime | None = Field(
        description="Last successful Tibber consumption sync"
    )


class ProfileCellOut(BaseModel):
    weekday: int = Field(description="0 = Monday, local time")
    hour: int = Field(description="Local clock hour 0-23")
    samples: int
    mean_kw: float
    median_kw: float
    p90_kw: float
    p95_kw: float
    max_kw: float


class HistoryProfile(BaseModel):
    series: HistorySeries = Field(
        description="whole: whole-home consumption; baseline: minus the nominal "
        "power of appliances the app had on (hours without decisions left out)"
    )
    days: int
    since: dt.datetime
    cells: list[ProfileCellOut] = Field(description="Only cells that have data")


class PeakOut(BaseModel):
    start: dt.datetime
    kw: float


class MonthPeaksOut(BaseModel):
    month: str = Field(description="Local month, YYYY-MM")
    peaks: list[PeakOut] = Field(
        description="Highest hour of each of the top days, highest first"
    )
    mean_top_kw: float
    realtime_max_kw: float | None = Field(
        description="Highest recorded realtime sample this month, if any"
    )


class HistoryPeaks(BaseModel):
    months: list[MonthPeaksOut]
