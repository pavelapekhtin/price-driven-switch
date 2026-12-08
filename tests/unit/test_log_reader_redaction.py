from pathlib import Path

import pytest

from price_driven_switch.api import log_reader

OLD = "oldTokenAbc123_-oldTokenAbc123_-oldTokenAb1"
NEW = "newTokenXyz987_-newTokenXyz987_-newTokenXy9"

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean_set():
    log_reader._known_tokens.clear()
    yield
    log_reader._known_tokens.clear()


def _log(tmp_path: Path, *messages: str) -> Path:
    file = tmp_path / "fast_api.log"
    file.write_text(
        "".join(f"2026-12-07 14:00:00 | INFO | {m}\n" for m in messages),
        encoding="utf-8",
    )
    return file


def test_replaced_token_stays_redacted(tmp_path) -> None:
    file = _log(tmp_path, f"a {OLD}", f"b {NEW}")
    log_reader.read_logs(file, 10, "INFO", "ALL", redact=OLD)
    out = log_reader.read_logs(file, 10, "INFO", "ALL", redact=NEW)
    assert [e.message for e in out.lines] == ["a [redacted]", "b [redacted]"]


def test_unknown_token_shape_is_redacted(tmp_path) -> None:
    file = _log(tmp_path, f"leak {OLD} end", "path /api/ui/settings/appliances ok")
    out = log_reader.read_logs(file, 10, "INFO", "ALL", redact=None)
    assert out.lines[0].message == "leak [redacted] end"
    assert out.lines[1].message == "path /api/ui/settings/appliances ok"
