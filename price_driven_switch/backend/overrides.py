"""Manual hour overrides per appliance (PDS-052), kept in `config/overrides.json`.

The file sits in the config volume next to settings.toml, so overrides survive
a container restart without adding daily noise to the user's settings. Shape:

    {"<appliance>": {"YYYY-MM-DD": {"<position>": "on" | "off"}}}

Dates are local calendar days. An hour is keyed by its **position in the day's
hourly price list** (`day_hours.hour_index`), not the wall-clock hour, so on a
23- or 25-hour DST day the positions run 0-22 or 0-24 and line up with the
prices and the scheduler's hours.

Past dates are pruned whenever the file is read or written. A missing file is
empty; a corrupt one is treated as empty and warned about once per process (the
next write replaces it).

Order of rules: the mode (setpoint or scheduler) decides first, overrides
replace the automatic value, then power limiting runs last and may still hold a
forced-on appliance off.
"""

import json
import os
import threading
from datetime import date
from typing import Literal

from loguru import logger

Forced = Literal["on", "off"]
DayOverrides = dict[int, Forced]
Overrides = dict[str, dict[str, DayOverrides]]

PATH_OVERRIDES = "price_driven_switch/config/overrides.json"

_write_lock = threading.Lock()
_warned: set[str] = set()


def reset_warnings() -> None:
    """Forget which corrupt files were warned about (for tests)."""
    _warned.clear()


def _parse(raw: object) -> Overrides:
    """Validated overrides from the file's JSON; ValueError on a wrong shape."""
    if not isinstance(raw, dict):
        raise ValueError("top level is not an object")
    result: Overrides = {}
    for appliance, days in raw.items():
        if not isinstance(days, dict):
            raise ValueError(f"{appliance!r} is not an object")
        result[str(appliance)] = {}
        for day, hours in days.items():
            date.fromisoformat(day)
            if not isinstance(hours, dict):
                raise ValueError(f"{appliance!r} {day} is not an object")
            parsed: DayOverrides = {}
            for hour, value in hours.items():
                if value not in ("on", "off"):
                    raise ValueError(f"{appliance!r} {day} {hour}: {value!r}")
                parsed[int(hour)] = value
            result[str(appliance)][day] = parsed
    return result


def _prune(data: Overrides, today: date) -> Overrides:
    """Drop past dates and empty entries."""
    pruned: Overrides = {}
    for appliance, days in data.items():
        kept = {
            day: hours
            for day, hours in days.items()
            if hours and date.fromisoformat(day) >= today
        }
        if kept:
            pruned[appliance] = kept
    return pruned


class OverrideStore:
    def __init__(self, path: str = PATH_OVERRIDES) -> None:
        self.path = path

    def load(self, today: date | None = None) -> Overrides:
        """All current overrides; past dates pruned."""
        today = today or date.today()
        if not os.path.exists(self.path):
            return {}
        try:
            with open(self.path, encoding="utf-8") as file:
                data = _parse(json.load(file))
        except (OSError, ValueError) as error:
            if self.path not in _warned:
                _warned.add(self.path)
                logger.warning(
                    f"[SYSTEM] Ignoring unreadable overrides file {self.path}: {error}"
                )
            return {}
        return _prune(data, today)

    def for_day(
        self, appliance: str, day: date, today: date | None = None
    ) -> DayOverrides:
        """One appliance's overrides for a date, by price-list position."""
        return dict(self.load(today).get(appliance, {}).get(day.isoformat(), {}))

    def day_all(self, day: date, today: date | None = None) -> dict[str, DayOverrides]:
        """Every appliance's overrides for a date."""
        key = day.isoformat()
        return {
            appliance: dict(days[key])
            for appliance, days in self.load(today).items()
            if key in days
        }

    def set_hour(
        self,
        appliance: str,
        day: date,
        hour: int,
        value: Forced | None,
        today: date | None = None,
    ) -> DayOverrides:
        """Force one hour on or off, or clear it (None, "Auto")."""
        with _write_lock:
            data = self.load(today)
            hours = data.setdefault(appliance, {}).setdefault(day.isoformat(), {})
            if value is None:
                hours.pop(hour, None)
            else:
                hours[hour] = value
            self._write(data, today)
        return self.for_day(appliance, day, today)

    def clear_day(
        self,
        appliance: str,
        day: date,
        today: date | None = None,
        keep_through: int | None = None,
    ) -> None:
        """Clear a day's overrides; positions up to `keep_through` are kept."""
        with _write_lock:
            data = self.load(today)
            days = data.get(appliance, {})
            key = day.isoformat()
            if keep_through is None:
                days.pop(key, None)
            elif key in days:
                days[key] = {
                    hour: value
                    for hour, value in days[key].items()
                    if hour <= keep_through
                }
            self._write(data, today)

    def _write(self, data: Overrides, today: date | None) -> None:
        pruned = _prune(data, today or date.today())
        serial = {
            appliance: {
                day: {str(hour): value for hour, value in sorted(hours.items())}
                for day, hours in sorted(days.items())
            }
            for appliance, days in pruned.items()
        }
        tmp = f"{self.path}.tmp"
        with open(tmp, mode="w", encoding="utf-8") as file:
            json.dump(serial, file, indent=2)
        os.replace(tmp, self.path)


def apply_overrides(hours: list[bool], forced: DayOverrides) -> list[bool]:
    """The day's hours with forced positions replacing the automatic value."""
    return [
        forced[hour] == "on" if hour in forced else on for hour, on in enumerate(hours)
    ]


def forced_list(forced: DayOverrides, length: int) -> list[Forced | None]:
    """Per position of the day: "on", "off" or None where the rule decides."""
    return [forced.get(hour) for hour in range(length)]
