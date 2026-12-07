import sys
from unittest.mock import MagicMock

import pytest

from price_driven_switch.api import logging_setup

LOG_FILE = "logs/fast_api.log"


def _sinks(monkeypatch: pytest.MonkeyPatch, in_docker: bool) -> list:
    if in_docker:
        monkeypatch.setenv("RUNNING_IN_DOCKER", "1")
    else:
        monkeypatch.delenv("RUNNING_IN_DOCKER", raising=False)
    fake_logger = MagicMock()
    monkeypatch.setattr(logging_setup, "logger", fake_logger)

    logging_setup.configure_logging()

    fake_logger.remove.assert_called_once_with()
    return [call.args[0] for call in fake_logger.add.call_args_list]


@pytest.mark.unit
@pytest.mark.parametrize("in_docker", [False, True], ids=["local", "docker"])
def test_configure_logging_adds_file_sink_exactly_once(
    monkeypatch: pytest.MonkeyPatch, in_docker: bool
) -> None:
    sinks = _sinks(monkeypatch, in_docker)

    assert sinks.count(LOG_FILE) == 1


@pytest.mark.unit
@pytest.mark.parametrize("in_docker", [False, True], ids=["local", "docker"])
def test_configure_logging_always_logs_to_stdout(
    monkeypatch: pytest.MonkeyPatch, in_docker: bool
) -> None:
    sinks = _sinks(monkeypatch, in_docker)

    assert sinks.count(sys.stdout) == 1
    assert len(sinks) == 2
