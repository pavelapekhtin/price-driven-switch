"""Month-to-date capacity state and the soft-cap guard (PDS-050).

Boundaries: a temporary SQLite history store, an in-memory HourRecorder for the
running hour, a fixed clock. Nothing calls Tibber.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from price_driven_switch.api import capacity_services, services
from price_driven_switch.api.state import AppState
from price_driven_switch.backend.history_recorder import HourRecorder
from price_driven_switch.backend.history_store import (
    ConsumptionHour,
    HistoryStore,
    RealtimeHour,
)

pytestmark = pytest.mark.unit

OSLO = ZoneInfo("Europe/Oslo")


def local(*args: int) -> datetime:
    return datetime(*args, tzinfo=OSLO).astimezone(UTC)


NOW = local(2026, 12, 13, 10, 0)  # start of the 10:00 hour


def settings(protect: bool = True, **section: Any) -> dict[str, Any]:
    return {
        "Appliances": {
            "Tank": {"Setpoint": 1.0, "Power": 2.0, "Priority": 1},
            "Floor": {"Setpoint": 1.0, "Power": 2.0, "Priority": 2},
        },
        "Settings": {
            "MaxPower": 12.0,
            "Timezone": "Europe/Oslo",
            "Capacity": {"ProtectCapacityStep": protect, "MarginKw": 1.0},
        }
        | section,
    }


@pytest.fixture
def store(tmp_path: Path) -> HistoryStore:
    return HistoryStore(str(tmp_path / "history.sqlite3"))


def seed_december(store: HistoryStore) -> None:
    # Day peaks 9.1, 9.0, 8.9 (+ a low day): average 9.0, step 3 (5-10 kW).
    store.upsert_consumption(
        [
            ConsumptionHour(local(2026, 12, 1, 18), 9.1, None),
            ConsumptionHour(local(2026, 12, 1, 19), 3.0, None),
            ConsumptionHour(local(2026, 12, 2, 18), 9.0, None),
            ConsumptionHour(local(2026, 12, 3, 18), 8.9, None),
            ConsumptionHour(local(2026, 12, 4, 18), 4.0, None),
            ConsumptionHour(local(2026, 11, 30, 18), 11.0, None),  # last month
        ]
    )


def test_guard_is_off_by_default_and_reads_nothing(store: HistoryStore) -> None:
    guard = capacity_services.capacity_guard(
        settings(protect=False), store, HourRecorder(), 9500, NOW
    )
    assert guard is None
    assert not Path(store.path).exists()


def test_guard_caps_below_the_step_boundary(store: HistoryStore) -> None:
    seed_december(store)
    guard = capacity_services.capacity_guard(
        settings(), store, HourRecorder(), 9500, NOW
    )
    assert guard is not None
    assert guard.soft_cap_kw == 9.0
    assert guard.free_level_kw == 8.9
    assert guard.projected_kw == 9.5
    assert guard.applies is True


def test_guard_does_not_restrict_an_hour_below_the_free_level(
    store: HistoryStore,
) -> None:
    seed_december(store)
    guard = capacity_services.capacity_guard(
        settings(), store, HourRecorder(), 5000, NOW
    )
    assert guard is not None and guard.applies is False


def test_guard_counts_the_running_hour_so_far(store: HistoryStore) -> None:
    seed_december(store)
    recorder = HourRecorder()
    hour = local(2026, 12, 13, 10)
    for _ in range(10):
        recorder.observe_power(hour, OSLO, 4000.0)
    assert recorder.mean_kw(hour) == 4.0
    half = hour + timedelta(minutes=30)
    guard = capacity_services.capacity_guard(settings(), store, recorder, 12000, half)
    assert guard is not None
    assert guard.projected_kw == pytest.approx(8.0)  # 4 so far, 12 for the rest
    assert guard.applies is False


def test_realtime_means_fill_hours_tibber_has_not_synced(
    store: HistoryStore,
) -> None:
    seed_december(store)
    # Today 08:00 from realtime only (consumption syncs once a day): 9.3 kW
    # becomes today's peak and the free level.
    store.merge_realtime_hours([RealtimeHour(local(2026, 12, 13, 8), 9900, 9300, 360)])
    hours = capacity_services.month_hours(store, OSLO, NOW)
    assert (local(2026, 12, 13, 8), 9.3) in hours
    guard = capacity_services.capacity_guard(
        settings(), store, HourRecorder(), 9200, NOW
    )
    assert guard is not None
    assert guard.free_level_kw == 9.3
    assert guard.applies is False


def test_consumption_wins_over_the_realtime_mean(store: HistoryStore) -> None:
    store.upsert_consumption([ConsumptionHour(local(2026, 12, 2, 18), 5.0, None)])
    store.merge_realtime_hours([RealtimeHour(local(2026, 12, 2, 18), 9900, 6000, 9)])
    assert capacity_services.month_hours(store, OSLO, NOW) == [
        (local(2026, 12, 2, 18), 5.0)
    ]


def test_incomplete_month_uses_the_previous_months_average(
    store: HistoryStore,
) -> None:
    seed_december(store)
    early = local(2027, 1, 1, 3)
    store.upsert_consumption([ConsumptionHour(local(2027, 1, 1, 1), 1.0, None)])
    guard = capacity_services.capacity_guard(
        settings(), store, HourRecorder(), 3000, early
    )
    # December average 9.0 (not the 1 kW of New Year's night): step 3.
    assert guard is not None and guard.soft_cap_kw == 9.0


def test_no_data_at_all_means_no_cap(store: HistoryStore) -> None:
    assert (
        capacity_services.capacity_guard(settings(), store, HourRecorder(), 9500, NOW)
        is None
    )


def seed_high_free_level(store: HistoryStore) -> None:
    # Day peaks 9.8, 9.6, 9.5: average 9.63, step 3, soft cap 9.0, but the
    # third-highest day (9.5) is the level today can reach at no cost.
    store.upsert_consumption(
        [
            ConsumptionHour(local(2026, 12, 1, 18), 9.8, None),
            ConsumptionHour(local(2026, 12, 2, 18), 9.6, None),
            ConsumptionHour(local(2026, 12, 3, 18), 9.5, None),
        ]
    )


def test_budget_never_drops_below_the_free_level(store: HistoryStore) -> None:
    seed_high_free_level(store)
    for watts in (9600, 8900):
        guard = capacity_services.capacity_guard(
            settings(), store, HourRecorder(), watts, NOW
        )
        assert guard is not None
        assert (guard.soft_cap_kw, guard.free_level_kw) == (9.0, 9.5)
        assert guard.budget_kw == 9.5
    assert capacity_services.stagger_soft_cap(settings(), store, NOW) == 9.5


def test_budget_is_the_soft_cap_when_the_free_level_is_below(
    store: HistoryStore,
) -> None:
    seed_december(store)
    guard = capacity_services.capacity_guard(
        settings(), store, HourRecorder(), 5000, NOW
    )
    assert guard is not None and guard.budget_kw == 9.0


def test_no_flapping_between_trim_and_reserve(
    store: HistoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_high_free_level(store)
    monkeypatch.setattr(capacity_services, "history_store", lambda: store)
    monkeypatch.setattr(capacity_services, "now", lambda: NOW)
    state = AppState()
    # 9.6 kW: above the 9.5 kW budget, one appliance is held off.
    first = services.limit_and_record(
        frame(), settings(), state, SimpleNamespace(power_reading=9600), log_start=False
    )
    assert first["on"].tolist() == [False, True]
    # 8.9 kW after the trim: 0.6 kW reserve, too little for the 2 kW appliance,
    # so it stays off instead of returning under MaxPower 12.
    second = services.limit_and_record(
        frame(), settings(), state, SimpleNamespace(power_reading=8900), log_start=False
    )
    assert second["on"].tolist() == [False, True]


def test_stagger_soft_cap_ignores_the_hour_condition(store: HistoryStore) -> None:
    seed_december(store)
    assert capacity_services.stagger_soft_cap(settings(), store, NOW) == 9.0
    assert capacity_services.stagger_soft_cap(settings(False), store, NOW) is None


def test_tomorrow_cap_has_no_free_level_term(store: HistoryStore) -> None:
    # Today's budget is 9.5 (free level); tomorrow's plan gets the soft cap.
    seed_high_free_level(store)
    assert capacity_services.stagger_soft_cap(settings(), store, NOW) == 9.5
    assert capacity_services.tomorrow_stagger_soft_cap(settings(), store, NOW) == 9.0
    assert (
        capacity_services.tomorrow_stagger_soft_cap(settings(False), store, NOW) is None
    )


def test_tomorrow_cap_ignores_the_running_hour(store: HistoryStore) -> None:
    # A 20 kW running hour (not finished) must not lift tomorrow's step.
    seed_december(store)
    store.merge_realtime_hours([RealtimeHour(local(2026, 12, 13, 10), 21000, 20000, 9)])
    assert capacity_services.tomorrow_stagger_soft_cap(settings(), store, NOW) == 9.0


def test_tomorrow_cap_in_a_new_month_uses_its_tariff(store: HistoryStore) -> None:
    # 31 Dec: tomorrow is January 2027 with no hours yet, so the step comes
    # from December (previous month, average 9.0) under tomorrow's tariff.
    seed_december(store)
    section = {
        "ProtectCapacityStep": True,
        "MarginKw": 1.0,
        "Periods": [
            {
                "ValidFrom": datetime(2026, 1, 1).date(),
                "Steps": [{"UpToKw": 20, "PricePerMonth": 1}, {"PricePerMonth": 2}],
            },
            {
                "ValidFrom": datetime(2027, 1, 1).date(),
                "Steps": [{"UpToKw": 12, "PricePerMonth": 1}, {"PricePerMonth": 2}],
            },
        ],
    }
    new_year_eve = local(2026, 12, 31, 10)
    # The running hour on 31 Dec is not finished and does not count.
    store.merge_realtime_hours([RealtimeHour(new_year_eve, 21000, 20000, 9)])
    assert (
        capacity_services.stagger_soft_cap(
            settings(Capacity=section), store, new_year_eve
        )
        == 19.0
    )
    assert (
        capacity_services.tomorrow_stagger_soft_cap(
            settings(Capacity=section), store, new_year_eve
        )
        == 11.0
    )


def test_summary_for_the_ui(store: HistoryStore) -> None:
    seed_december(store)
    recorder = HourRecorder()
    recorder.observe_power(NOW, OSLO, 9500.0)
    summary = capacity_services.capacity_summary(settings(), store, recorder, NOW)
    assert summary.month == "2026-12"
    assert summary.tariff_valid_from.isoformat() == "2026-01-01"
    # The running hour (9.5 so far) is today's peak and counts, flagged live.
    assert [(p.kw, p.live) for p in summary.peaks] == [
        (9.5, True),
        (9.1, False),
        (9.0, False),
    ]
    assert summary.average_kw == pytest.approx(9.2)
    assert summary.complete is True
    assert (summary.step.index, summary.step.price_per_month) == (3, 415)
    assert summary.headroom_up_kw == pytest.approx(0.8)
    assert summary.headroom_down_kw == pytest.approx(4.2)
    assert summary.next_step_extra_per_month == 185  # 600 - 415 in 2026
    assert summary.lower_step_saving_per_month == 165
    assert summary.soft_cap_kw == 9.0


def test_summary_lists_every_step_of_the_tariff_in_force(
    store: HistoryStore,
) -> None:
    # The Usage heatmap bins hours by the tariff's step bounds (PDS-097).
    summary = capacity_services.capacity_summary(settings(), store, HourRecorder(), NOW)
    assert [(s.index, s.lower_kw, s.upper_kw) for s in summary.steps[:5]] == [
        (1, 0.0, 2),
        (2, 2, 5),
        (3, 5, 10),
        (4, 10, 15),
        (5, 15, 20),
    ]
    assert summary.steps[-1].upper_kw is None
    assert summary.steps[2].price_per_month == 415


def test_summary_without_a_tariff_has_no_steps(store: HistoryStore) -> None:
    summary = capacity_services.capacity_summary(
        settings(Capacity={"Periods": []}), store, HourRecorder(), NOW
    )
    assert summary.tariff_valid_from is None
    assert summary.steps == []


def test_summary_uses_the_2027_table_from_new_year(store: HistoryStore) -> None:
    store.upsert_consumption([ConsumptionHour(local(2027, 1, 2, 18), 9.0, None)])
    summary = capacity_services.capacity_summary(
        settings(), store, HourRecorder(), local(2027, 1, 5, 12)
    )
    assert summary.step is not None
    assert summary.step.price_per_month == 550
    assert summary.next_step_extra_per_month == 450
    assert summary.complete is False


def test_summary_of_an_empty_month(store: HistoryStore) -> None:
    summary = capacity_services.capacity_summary(
        settings(False), store, HourRecorder(), NOW
    )
    assert summary.peaks == []
    assert summary.average_kw is None
    assert summary.step is None
    assert summary.protect is False


# limit_and_record with the guard


def frame() -> pd.DataFrame:
    return pd.DataFrame(
        {"Power": [2.0, 2.0], "Priority": [1, 2], "on": [True, True]},
        index=pd.Index(["Tank", "Floor"], name="Appliance"),
    )


def run_limit(
    config: dict, store: HistoryStore, watts: int, monkeypatch: pytest.MonkeyPatch
) -> pd.DataFrame:
    monkeypatch.setattr(capacity_services, "history_store", lambda: store)
    monkeypatch.setattr(capacity_services, "now", lambda: NOW)
    tibber = SimpleNamespace(power_reading=watts)
    return services.limit_and_record(
        frame(), config, AppState(), tibber, log_start=False
    )


def test_limit_and_record_uses_the_soft_cap(
    store: HistoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_december(store)
    # 9.5 kW: under MaxPower 12, over the 9 kW soft cap in an hour that would
    # raise the month's third-highest day peak.
    assert run_limit(settings(), store, 9500, monkeypatch)["on"].tolist() == [
        False,
        True,
    ]


def test_limit_and_record_without_protection_is_unchanged(
    store: HistoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_december(store)
    assert run_limit(settings(False), store, 9500, monkeypatch)["on"].tolist() == [
        True,
        True,
    ]
