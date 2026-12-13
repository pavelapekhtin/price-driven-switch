# mypy: disable-error-code="index"
import logging
import os
import threading
from copy import deepcopy
from datetime import date
from shutil import move
from tempfile import NamedTemporaryFile
from typing import Any, Literal

import toml
from dotenv import load_dotenv, set_key
from loguru import logger
from pydantic import BaseModel, Field, model_validator

from price_driven_switch.backend.capacity import CapacityConfig

load_dotenv("price_driven_switch/config/.env", verbose=True)

PATH_SETTINGS = "price_driven_switch/config/settings.toml"

default_settings_toml = {
    "Appliances": {
        "Boiler 1": {"Power": 1.5, "Priority": 2, "Setpoint": 0.5},
        "Boiler 2": {"Power": 1.0, "Priority": 1, "Setpoint": 0.5},
        "Bathroom Floor": {"Power": 0.8, "Priority": 3, "Setpoint": 0.5},
    },
    "Settings": {
        "MaxPower": 0.0,
        "Timezone": "Europe/Oslo",
        "IncludeGridRent": True,
        "GridRent": {
            "JanMar": {"Day": 50.94, "Night": 38.21},
            "AprDec": {"Day": 59.86, "Night": 47.13},
            # Date-effective tariffs (see backend/grid_rent.py). New installs get
            # BKK's 2027 tariff; existing files are never given one automatically.
            "Periods": [
                {
                    "ValidFrom": "2027-01-01",
                    "NightStart": 20,
                    "NightEnd": 8,
                    "JanMar": {"Day": 60.0, "Night": 30.0},
                    "AprDec": {"Day": 60.0, "Night": 30.0},
                }
            ],
        },
    },
}

# Default grid rent settings to add if missing
default_grid_rent_settings = {
    "IncludeGridRent": True,
    "GridRent": {
        "JanMar": {"Day": 50.94, "Night": 38.21},
        "AprDec": {"Day": 59.86, "Night": 47.13},
    },
}


class PropagateHandler(logging.Handler):
    def emit(self, record) -> None:  # noqa: ANN001
        logging.getLogger(record.name).handle(record)


logger.add(PropagateHandler(), format="{message} {extra}")


def ensure_grid_rent_settings(data: dict) -> dict:
    """
    Ensure grid rent settings are present in the settings data.
    If they are missing, add them with default values.

    Args:
        data: The settings data dictionary

    Returns:
        Updated data dictionary with grid rent settings ensured
    """
    # Create a deep copy to avoid modifying the original
    data_copy = deepcopy(data)

    if "Settings" not in data_copy:
        data_copy["Settings"] = {}

    settings = data_copy["Settings"]
    if not isinstance(settings, dict):
        settings = {}
        data_copy["Settings"] = settings

    updated = False

    # Check if IncludeGridRent is missing
    if "IncludeGridRent" not in settings:
        settings["IncludeGridRent"] = default_grid_rent_settings["IncludeGridRent"]
        logger.info("Added missing IncludeGridRent setting with default value")
        updated = True

    # Check if GridRent is missing
    if "GridRent" not in settings:
        settings["GridRent"] = default_grid_rent_settings["GridRent"]
        logger.info("Added missing GridRent settings with default values")
        updated = True
    else:
        # Check if GridRent has the required structure
        grid_rent = settings["GridRent"]
        if not isinstance(grid_rent, dict):
            settings["GridRent"] = default_grid_rent_settings["GridRent"]
            logger.info("Replaced invalid GridRent structure with default values")
            updated = True
        else:
            # Check for required periods
            for period in ["JanMar", "AprDec"]:
                if period not in grid_rent:
                    grid_rent[period] = default_grid_rent_settings["GridRent"][period]
                    logger.info(f"Added missing {period} grid rent settings")
                    updated = True
                else:
                    # Check for required rate types
                    period_rates = grid_rent[period]
                    if not isinstance(period_rates, dict):
                        grid_rent[period] = default_grid_rent_settings["GridRent"][
                            period
                        ]
                        logger.info(
                            f"Replaced invalid {period} structure with default values"
                        )
                        updated = True
                    else:
                        for rate_type in ["Day", "Night"]:
                            if rate_type not in period_rates:
                                period_rates[rate_type] = default_grid_rent_settings[
                                    "GridRent"
                                ][period][rate_type]
                                logger.info(f"Added missing {period} {rate_type} rate")
                                updated = True

    if updated:
        logger.info("Grid rent settings have been updated with missing values")

    return data_copy


def create_default_settings_if_none(
    path: str = PATH_SETTINGS,
) -> None:
    if not os.path.exists(path):
        data = default_settings_toml
        with open(path, "w", encoding="utf-8") as file:
            toml.dump(data, file)
            logger.debug(f"Default settings file created at {path}")
    else:
        logger.debug(f"Settings file found at {path}")
        # Check and update existing file for missing grid rent settings
        try:
            with open(path, encoding="utf-8") as file:
                data = toml.load(file)

            # Ensure grid rent settings are present
            updated_data = ensure_grid_rent_settings(data)

            # Save back if changes were made
            if updated_data != data:
                with open(path, "w", encoding="utf-8") as file:
                    toml.dump(updated_data, file)
                logger.info(
                    f"Updated settings file at {path} with missing grid rent settings"
                )
        except Exception as e:
            logger.warning(f"Could not check/update grid rent settings in {path}: {e}")


ApplianceMode = Literal["price_limit", "cheapest_hours"]


class Appliance(BaseModel):
    """One appliance. Files without Mode keep working as `price_limit`.

    `price_limit`: on when Setpoint >= the hour's price offset.
    `cheapest_hours`: on in the HoursPerDay hours the scheduler picks
    (backend/scheduler.py), spaced by Spread; Setpoint is ignored.
    """

    Power: float
    Priority: int = Field(..., ge=1)
    Setpoint: float = Field(..., ge=0, le=1)  # Setpoint must be between 0 and 1
    Mode: ApplianceMode = "price_limit"
    HoursPerDay: int | None = Field(default=None, ge=1, le=24)
    Spread: float = Field(default=0.5, ge=0, le=1)
    # Per-window on-hour limits, both modes (PDS-051); windows follow the
    # grid-rent tariff's night hours. Missing = no limit.
    DayMinHours: int = Field(default=0, ge=0, le=24)
    DayMaxHours: int | None = Field(default=None, ge=0, le=24)
    NightMinHours: int = Field(default=0, ge=0, le=24)
    NightMaxHours: int | None = Field(default=None, ge=0, le=24)

    @model_validator(mode="after")
    def hours_when_cheapest(self) -> "Appliance":
        if self.Mode == "cheapest_hours" and self.HoursPerDay is None:
            raise ValueError("HoursPerDay is required in cheapest_hours mode")
        for low, high in (
            (self.DayMinHours, self.DayMaxHours),
            (self.NightMinHours, self.NightMaxHours),
        ):
            if high is not None and low > high:
                raise ValueError("a window's minimum hours exceed its maximum")
        return self


class GridRentRates(BaseModel):
    Day: float
    Night: float


class GridRentPeriod(BaseModel):
    """A tariff that applies from ValidFrom until the next period starts."""

    ValidFrom: date
    NightStart: int = Field(default=22, ge=0, le=23)
    NightEnd: int = Field(default=6, ge=0, le=23)
    JanMar: GridRentRates
    AprDec: GridRentRates


class GridRentConfig(BaseModel):
    """Base tariff (night 22-06, applies before the first period) plus periods."""

    JanMar: GridRentRates
    AprDec: GridRentRates
    Periods: list[GridRentPeriod] = []


class Settings(BaseModel):
    # MaxPower is the active limit (0 = limiting off). PowerBudget remembers the
    # last budget so turning limiting off and on again keeps it (PDS-068).
    MaxPower: float = Field(..., ge=0)
    PowerBudget: float = Field(default=0.0, ge=0)
    Timezone: str
    IncludeGridRent: bool = True
    GridRent: GridRentConfig = Field(
        default=GridRentConfig(
            JanMar=GridRentRates(Day=50.94, Night=38.21),
            AprDec=GridRentRates(Day=59.86, Night=47.13),
        )
    )
    UseNorgespris: bool = False
    NorgesprisRate: float = Field(default=50.0, ge=0)
    # Joint scheduling of cheapest_hours appliances (PDS-092), default off.
    # StaggerTolerance is a share of the day's price range; the target cap is
    # MaxPower minus BaselineKw (untracked load).
    Stagger: bool = False
    StaggerTolerance: float = Field(default=0.05, ge=0, le=1)
    BaselineKw: float = Field(default=0.0, ge=0)
    # Consumption history in config/history.sqlite3 (PDS-039).
    HistoryRecording: bool = True
    HistoryRetentionMonths: int = Field(default=13, ge=1, le=120)
    # Capacity tariff steps and the "protect the step" soft cap (PDS-050),
    # default off; see backend/capacity.py.
    Capacity: CapacityConfig = Field(default_factory=CapacityConfig)


class TomlStructure(BaseModel):
    Appliances: dict[str, Appliance]
    Settings: Settings

    @model_validator(mode="before")
    @classmethod
    def check_timezone_key_exists(cls, values: str) -> Any:
        settings = values.get("Settings")  # type: ignore
        if settings is None:
            raise ValueError("Missing 'Settings' section in TOML file")

        timezone = settings["Timezone"]
        if timezone is None or timezone == "":
            raise ValueError("Missing or empty 'Timezone' key in 'Settings'")

        return values


def validate_settings(data: dict) -> None:
    try:
        TomlStructure(**data)
    except ValueError as error:
        raise ValueError("Invalid settings.toml file") from error


# for streamlit consistent file updates
debounce_time = 0.5  # seconds
debounce_timer = None
file_lock = threading.Lock()


def load_settings_file(path: str = PATH_SETTINGS) -> dict:
    with file_lock, open(path, encoding="utf-8") as toml_file:
        settings = toml.load(toml_file)
        # Ensure grid rent settings are present
        settings = ensure_grid_rent_settings(settings)
        validate_settings(settings)
        return settings


def load_global_settings() -> dict:
    return load_settings_file().get("Settings", {})


def update_max_power(data_dict: dict[str, Any], new_max_power: float) -> dict[str, Any]:
    if "Settings" in data_dict:
        data_dict["Settings"]["MaxPower"] = new_max_power
    return data_dict


def _write_settings(new_settings: dict, path: str) -> None:
    logger.debug(f"Saving settings to {path}")
    with file_lock:
        with NamedTemporaryFile("w", delete=False) as tmp:
            toml.dump(new_settings, tmp)
        move(tmp.name, path)


def save_settings(new_settings: dict, path: str = PATH_SETTINGS) -> None:
    """Validate and save after a short debounce (for Streamlit's rapid reruns)."""
    # Ensure grid rent settings are present before saving
    new_settings = ensure_grid_rent_settings(new_settings)
    validate_settings(new_settings)
    logger.debug(f"Got settings dict: \n {new_settings}")

    def write() -> None:
        _write_settings(new_settings, path)

    global debounce_timer
    if debounce_timer:
        debounce_timer.cancel()
    debounce_timer = threading.Timer(debounce_time, write)
    logger.debug(f"Waiting {debounce_time} seconds before saving settings")
    debounce_timer.start()


def save_settings_now(new_settings: dict, path: str = PATH_SETTINGS) -> None:
    """Validate and write at once, cancelling any pending debounced save.

    Used by the HTTP API, where a read right after a write must see it.
    Raises ``ValueError`` and writes nothing when the settings are invalid.
    """
    new_settings = ensure_grid_rent_settings(new_settings)
    validate_settings(new_settings)
    global debounce_timer
    if debounce_timer:
        debounce_timer.cancel()
        debounce_timer = None
    _write_settings(new_settings, path)


def save_api_key(api_key: str) -> None:
    set_key("price_driven_switch/config/.env", "TIBBER_TOKEN", api_key)
    os.environ["TIBBER_TOKEN"] = api_key


def get_package_version_from_toml() -> str:
    with open("pyproject.toml", encoding="utf-8") as file:
        data = toml.load(file)
        return data["project"]["version"]


create_default_settings_if_none()
