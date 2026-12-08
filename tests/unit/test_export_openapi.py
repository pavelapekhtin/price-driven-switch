"""scripts/export_openapi.py feeds the web/ client its generated types (PDS-054)."""

import json
import runpy
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "export_openapi.py"


@pytest.mark.unit
def test_export_openapi_writes_the_ui_paths(tmp_path: Path) -> None:
    out = tmp_path / "openapi.json"
    export = runpy.run_path(str(SCRIPT))["export_openapi"]

    export(out)

    schema = json.loads(out.read_text())
    assert "/api/ui/prices" in schema["paths"]
    assert "/api/ui/status" in schema["paths"]
    assert out.read_text().endswith("\n")


@pytest.mark.unit
def test_export_openapi_is_stable(tmp_path: Path) -> None:
    """Two exports are byte-identical, so the committed file only diffs on change."""
    export = runpy.run_path(str(SCRIPT))["export_openapi"]
    a, b = tmp_path / "a.json", tmp_path / "b.json"

    export(a)
    export(b)

    assert a.read_text() == b.read_text()
