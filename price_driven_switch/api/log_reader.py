"""Read the API log file for /api/ui/logs.

Lines follow `logging_setup.LOG_FORMAT` (`YYYY-MM-DD HH:mm:ss | LEVEL | message`).
A line without that prefix (a traceback, a multi-line message) is joined to the
entry before it. Categories match the Streamlit Status page's filters:
SWITCH for [SWITCH]/[DECISION]/[PRICE]/[POWER]/[SUMMARY], SYSTEM for
[SESSION]/[CONFIG]/[ERROR], TIBBER for Tibber connection messages, else OTHER.
"""

import re
from collections import deque
from datetime import datetime
from pathlib import Path

from price_driven_switch.api import ui_schemas as s

LEVEL_ORDER = {
    "TRACE": 5,
    "DEBUG": 10,
    "INFO": 20,
    "SUCCESS": 25,
    "WARNING": 30,
    "ERROR": 40,
    "CRITICAL": 50,
}

LINE_PATTERN = re.compile(
    r"^(?P<time>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \| (?P<level>[A-Z]+)\s*\| "
    r"(?P<message>.*)$"
)
# Tibber tokens are 43 URL-safe base64 characters. Requiring a letter and a digit
# keeps ordinary long words and paths out. Backstop for tokens never seen here.
TOKEN_SHAPE = re.compile(
    r"(?<![A-Za-z0-9_-])(?=[A-Za-z0-9_-]*[A-Za-z])(?=[A-Za-z0-9_-]*\d)"
    r"[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])"
)
# Every token seen by read_logs, kept in memory only for the process lifetime so a
# replaced token stays redacted in older lines. Never written to disk or logs.
_known_tokens: set[str] = set()

CATEGORY_PATTERNS: list[tuple[s.LogCategory, re.Pattern[str]]] = [
    ("SWITCH", re.compile(r"\[(SWITCH|DECISION|PRICE|POWER|SUMMARY)\]")),
    ("SYSTEM", re.compile(r"\[(SESSION|CONFIG|ERROR)\]")),
    ("TIBBER", re.compile(r"tibber|subscription|power reading", re.IGNORECASE)),
]


def categorize(message: str) -> s.LogCategory:
    for category, pattern in CATEGORY_PATTERNS:
        if pattern.search(message):
            return category
    return "OTHER"


def parse_lines(lines: list[str]) -> list[s.LogLine]:
    entries: list[s.LogLine] = []
    for raw in lines:
        line = raw.rstrip("\n")
        match = LINE_PATTERN.match(line)
        if match:
            message = match["message"].strip()
            entries.append(
                s.LogLine(
                    time=datetime.strptime(match["time"], "%Y-%m-%d %H:%M:%S"),
                    level=match["level"],
                    category=categorize(message),
                    message=message,
                )
            )
        elif entries and line.strip():
            entries[-1].message += "\n" + line
        elif line.strip():
            entries.append(
                s.LogLine(time=None, level="INFO", category="OTHER", message=line)
            )
    return entries


def _redact(message: str) -> str:
    for token in sorted(_known_tokens, key=len, reverse=True):
        message = message.replace(token, "[redacted]")
    return TOKEN_SHAPE.sub("[redacted]", message)


def read_logs(
    path: str | Path,
    lines: int,
    level: s.LogLevel,
    category: s.LogCategoryFilter,
    redact: str | None = None,
) -> s.LogsResponse:
    """The last `lines` entries at `level` or above in `category`.

    Any occurrence of `redact` (the Tibber token), of a token seen earlier in this
    process, or of anything shaped like a Tibber token becomes "[redacted]".
    """
    if redact and redact != "None":
        _known_tokens.add(redact)
    file = Path(path)
    if not file.exists():
        return s.LogsResponse(file_found=False, lines=[])
    with open(file, encoding="utf-8", errors="replace") as handle:
        entries = parse_lines(handle.readlines())
    minimum = LEVEL_ORDER[level]
    kept: deque[s.LogLine] = deque(maxlen=lines)
    for entry in entries:
        if LEVEL_ORDER.get(entry.level, LEVEL_ORDER["INFO"]) < minimum:
            continue
        if category != "ALL" and entry.category != category:
            continue
        entry.message = _redact(entry.message)
        kept.append(entry)
    return s.LogsResponse(file_found=True, lines=list(kept))
