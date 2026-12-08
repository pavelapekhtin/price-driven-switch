"""Manual hour overrides: the config/overrides.json store (PDS-052)."""

import json
from datetime import date
from pathlib import Path

import pytest
from loguru import logger

from price_driven_switch.backend import overrides as overrides_module
from price_driven_switch.backend.overrides import OverrideStore, apply_overrides

pytestmark = pytest.mark.unit

TODAY = date(2026, 12, 8)
TOMORROW = date(2026, 12, 9)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "overrides.json"


@pytest.fixture
def warnings() -> list[str]:
    messages: list[str] = []
    handler = logger.add(messages.append, format="{message}", level="WARNING")
    overrides_module.reset_warnings()
    yield messages
    logger.remove(handler)


def test_missing_file_starts_empty(path: Path, warnings: list[str]) -> None:
    store = OverrideStore(str(path))
    assert store.for_day("Boiler", TODAY, today=TODAY) == {}
    assert warnings == []


def test_set_and_read_back_after_restart(path: Path) -> None:
    OverrideStore(str(path)).set_hour("Boiler", TODAY, 18, "on", today=TODAY)
    OverrideStore(str(path)).set_hour("Boiler", TOMORROW, 3, "off", today=TODAY)

    # A fresh store (a restarted container) reads the same file.
    store = OverrideStore(str(path))
    assert store.for_day("Boiler", TODAY, today=TODAY) == {18: "on"}
    assert store.for_day("Boiler", TOMORROW, today=TODAY) == {3: "off"}
    assert json.loads(path.read_text()) == {
        "Boiler": {"2026-12-08": {"18": "on"}, "2026-12-09": {"3": "off"}}
    }


def test_auto_clears_one_hour_and_empty_entries_are_dropped(path: Path) -> None:
    store = OverrideStore(str(path))
    store.set_hour("Boiler", TODAY, 18, "on", today=TODAY)
    store.set_hour("Boiler", TODAY, 18, None, today=TODAY)
    assert store.for_day("Boiler", TODAY, today=TODAY) == {}
    assert json.loads(path.read_text()) == {}


def test_clear_day(path: Path) -> None:
    store = OverrideStore(str(path))
    store.set_hour("Boiler", TODAY, 18, "on", today=TODAY)
    store.set_hour("Boiler", TODAY, 19, "off", today=TODAY)
    store.set_hour("Boiler", TOMORROW, 1, "on", today=TODAY)
    store.clear_day("Boiler", TODAY, today=TODAY)
    assert store.for_day("Boiler", TODAY, today=TODAY) == {}
    assert store.for_day("Boiler", TOMORROW, today=TODAY) == {1: "on"}


def test_clear_day_keeps_positions_through_keep_through(path: Path) -> None:
    store = OverrideStore(str(path))
    for hour, value in ((3, "on"), (14, "off"), (15, "on"), (20, "off")):
        store.set_hour("Boiler", TODAY, hour, value, today=TODAY)
    store.clear_day("Boiler", TODAY, today=TODAY, keep_through=14)
    assert store.for_day("Boiler", TODAY, today=TODAY) == {3: "on", 14: "off"}


def test_past_dates_are_pruned_on_read_and_write(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "Boiler": {"2026-12-07": {"5": "on"}, "2026-12-08": {"20": "off"}},
                "Floor": {"2026-12-01": {"1": "on"}},
            }
        )
    )
    store = OverrideStore(str(path))
    assert store.load(today=TODAY) == {"Boiler": {"2026-12-08": {20: "off"}}}
    store.set_hour("Boiler", TOMORROW, 2, "on", today=TODAY)
    assert json.loads(path.read_text()) == {
        "Boiler": {"2026-12-08": {"20": "off"}, "2026-12-09": {"2": "on"}}
    }


def test_corrupt_file_starts_empty_and_warns_once(
    path: Path, warnings: list[str]
) -> None:
    path.write_text("{not json")
    store = OverrideStore(str(path))
    assert store.load(today=TODAY) == {}
    assert store.for_day("Boiler", TODAY, today=TODAY) == {}
    assert len(warnings) == 1
    assert "overrides" in warnings[0]
    # Writing replaces the corrupt file with a valid one.
    store.set_hour("Boiler", TODAY, 18, "on", today=TODAY)
    assert store.for_day("Boiler", TODAY, today=TODAY) == {18: "on"}


def test_wrong_shape_is_treated_as_corrupt(path: Path, warnings: list[str]) -> None:
    path.write_text(json.dumps({"Boiler": {"2026-12-08": {"18": "maybe"}}}))
    assert OverrideStore(str(path)).load(today=TODAY) == {}
    assert len(warnings) == 1


def test_apply_overrides_replaces_the_automatic_value() -> None:
    hours = [True, False, True, False]
    assert apply_overrides(hours, {1: "on", 2: "off"}) == [True, True, False, False]
    # Positions past the day are ignored.
    assert apply_overrides(hours, {9: "on"}) == hours


def test_forced_list() -> None:
    assert overrides_module.forced_list({1: "on", 3: "off"}, 4) == [
        None,
        "on",
        None,
        "off",
    ]
