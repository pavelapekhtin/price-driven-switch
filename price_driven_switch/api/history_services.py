"""Read side of the consumption history for /api/ui/history (PDS-039).

Reads only the SQLite store; never calls Tibber, never writes.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from price_driven_switch.api import history_schemas as h
from price_driven_switch.backend.consumption import LAST_SYNC_KEY
from price_driven_switch.backend.day_hours import settings_timezone
from price_driven_switch.backend.history_recorder import history_settings
from price_driven_switch.backend.history_stats import (
    baseline_hours,
    monthly_peaks,
    monthly_realtime_max_kw,
    weekday_hour_profile,
)
from price_driven_switch.backend.history_store import (
    HistoryStore,
    parse_key,
    retention_cutoff,
)


def now() -> datetime:
    return datetime.now(UTC)


def build_status(settings: dict[str, Any]) -> h.HistoryStatus:
    tz = settings_timezone(settings)
    recording, months = history_settings(settings)
    store = HistoryStore()
    counts = store.counts()
    rows = store.consumption()
    last_sync = store.get_meta(LAST_SYNC_KEY)
    return h.HistoryStatus(
        recording=recording,
        retention_months=months,
        consumption_hours=counts["consumption"],
        appliance_hours=counts["appliance"],
        realtime_hours=counts["realtime"],
        first_hour=rows[0].start.astimezone(tz) if rows else None,
        last_hour=rows[-1].start.astimezone(tz) if rows else None,
        last_sync_at=parse_key(last_sync).astimezone(tz) if last_sync else None,
    )


def build_profile(
    settings: dict[str, Any], series: h.HistorySeries, days: int
) -> h.HistoryProfile:
    tz = settings_timezone(settings)
    since = now() - timedelta(days=days)
    store = HistoryStore()
    consumption = store.consumption(since=since)
    if series == "baseline":
        hours = baseline_hours(consumption, store.appliance_hours(since=since))
    else:
        hours = [(row.start, row.kwh) for row in consumption]
    cells = weekday_hour_profile(hours, tz)
    return h.HistoryProfile(
        series=series,
        days=days,
        since=since.astimezone(tz),
        cells=[h.ProfileCellOut(**cell.__dict__) for cell in cells],
    )


def build_peaks(settings: dict[str, Any], months: int, top: int) -> h.HistoryPeaks:
    tz = settings_timezone(settings)
    month_start = (
        now().astimezone(tz).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    )
    since = retention_cutoff(month_start, months - 1)
    store = HistoryStore()
    hours = [(row.start, row.kwh) for row in store.consumption(since=since)]
    realtime = monthly_realtime_max_kw(store.realtime_hours(since=since), tz)
    return h.HistoryPeaks(
        months=[
            h.MonthPeaksOut(
                month=month.month,
                peaks=[
                    h.PeakOut(start=p.start.astimezone(tz), kw=p.kw)
                    for p in month.peaks
                ],
                mean_top_kw=month.mean_top_kw,
                realtime_max_kw=realtime.get(month.month),
            )
            for month in monthly_peaks(hours, tz, top=top)
        ]
    )
