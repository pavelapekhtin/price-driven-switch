"""Guards against typos in scripts/release.sh."""

import re
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "release.sh"


@pytest.mark.unit
def test_release_script_redirects_only_to_dev_null():
    """Every `>/…null` redirect targets /dev/null (it once said /staging/null)."""
    targets = re.findall(r">\s*(/\S*null)\b", SCRIPT.read_text())
    assert targets, "expected at least one redirect to /dev/null"
    assert set(targets) == {"/dev/null"}
