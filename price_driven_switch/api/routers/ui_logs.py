from typing import Annotated

from fastapi import APIRouter, Query

from price_driven_switch.api import ui_services
from price_driven_switch.api.log_reader import read_logs
from price_driven_switch.api.logging_setup import LOG_FILE
from price_driven_switch.api.ui_schemas import LogCategoryFilter, LogLevel, LogsResponse

router = APIRouter()


@router.get("/logs")
async def logs(
    lines: Annotated[int, Query(ge=1, le=3000)] = 100,
    level: LogLevel = "INFO",
    category: LogCategoryFilter = "ALL",
) -> LogsResponse:
    """The last `lines` log entries at `level` or above, filtered by category."""
    return read_logs(
        LOG_FILE, lines, level, category, redact=ui_services.stored_token()
    )
