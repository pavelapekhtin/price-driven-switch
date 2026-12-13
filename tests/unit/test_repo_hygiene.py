"""Repo wiring checks: workflow build paths and the local Python pin."""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.unit


def _tracked() -> set[str]:
    """Tracked paths; empty outside a git checkout (the tests then skip)."""
    try:
        out = subprocess.run(
            ["git", "ls-files"], cwd=ROOT, check=True, capture_output=True, text=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return set()
    return set(out.splitlines())


def test_workflow_file_paths_match_tracked_files_exactly():
    tracked = _tracked()
    if not tracked:
        pytest.skip("not a git checkout")
    pattern = re.compile(r"^\s*file:\s*(\S+)\s*$", re.MULTILINE)
    found = []
    for wf in (ROOT / ".github" / "workflows").glob("*.yml"):
        for m in pattern.finditer(wf.read_text()):
            found.append((wf.name, m.group(1).removeprefix("./")))
    assert found, "expected at least one build `file:` in the workflows"
    for name, path in found:
        assert path in tracked, f"{name}: {path} is not a tracked path (case matters)"


def test_python_version_pin_is_tracked_and_311():
    tracked = _tracked()
    if not tracked:
        pytest.skip("not a git checkout")
    assert ".python-version" in tracked
    assert (ROOT / ".python-version").read_text().strip().startswith("3.11")


@pytest.mark.parametrize(
    "path",
    [
        "price_driven_switch/config/history.sqlite3",
        "price_driven_switch/config/history.sqlite3-journal",
    ],
)
def test_history_store_is_gitignored(path):
    """PDS-039: the consumption history is personal data, never committed."""
    if not _tracked():
        pytest.skip("not a git checkout")
    result = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT, check=False)
    assert result.returncode == 0, f"{path} is not gitignored"


def test_history_store_is_kept_out_of_the_image_build():
    lines = (ROOT / ".dockerignore").read_text().splitlines()
    assert "**/history.sqlite3*" in lines
