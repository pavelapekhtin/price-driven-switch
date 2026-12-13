"""Response model for the read-only /api/ui/capacity endpoint (PDS-050).

Kept apart from `ui_schemas.py` like the history models. Power in kW (an
hour's kWh is its average kW), prices in kr per month including VAT, times
aware local datetimes. Nothing here carries the Tibber token.
"""

import datetime as dt

from pydantic import BaseModel, Field


class CapacityStepOut(BaseModel):
    index: int = Field(description="1-based step number in the tariff")
    lower_kw: float = Field(description="Averages above this fall in the step")
    upper_kw: float | None = Field(
        description="Averages up to and including this (none: open top step)"
    )
    price_per_month: float = Field(description="kr per month including VAT")


class CapacityPeakOut(BaseModel):
    day: dt.date = Field(description="Local date of the peak")
    start: dt.datetime = Field(description="Start of the peak hour")
    kw: float = Field(description="The hour's average kW")
    live: bool = Field(description="The running hour, its mean so far")


class CapacityResponse(BaseModel):
    month: str = Field(description="Local month, YYYY-MM")
    protect: bool = Field(description="Settings.Capacity.ProtectCapacityStep")
    margin_kw: float = Field(description="Settings.Capacity.MarginKw")
    tariff_valid_from: dt.date | None = Field(
        description="ValidFrom of the tariff period in force (none: no tariff)"
    )
    peak_count: int = Field(description="How many peaks the step averages")
    one_per_day: bool = Field(description="At most one peak per day")
    peaks: list[CapacityPeakOut] = Field(description="Month-to-date, highest first")
    average_kw: float | None = Field(description="Mean of the peaks so far")
    complete: bool = Field(description="As many peaks as the rule counts")
    step: CapacityStepOut | None = Field(description="Step of the average")
    headroom_up_kw: float | None = Field(
        description="kW the average can still rise within the step"
    )
    headroom_down_kw: float | None = Field(
        description="kW the average must fall to reach the step below"
    )
    next_step_extra_per_month: float | None = Field(
        description="Extra kr per month in the step above"
    )
    lower_step_saving_per_month: float | None = Field(
        description="kr per month saved in the step below"
    )
    soft_cap_kw: float | None = Field(
        description="The step's upper bound minus the margin"
    )
    steps: list[CapacityStepOut] = Field(
        description="Every step of the tariff in force, lowest first (none: no "
        "tariff); the Usage heatmap bins hours by these bounds",
    )
