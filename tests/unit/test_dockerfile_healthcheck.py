"""The app image declares a HEALTHCHECK probing both ports with python (no curl in slim)."""

from pathlib import Path

import pytest

DOCKERFILE = Path(__file__).resolve().parents[2] / "price_driven_switch" / "dockerfile"


@pytest.mark.unit
def test_dockerfile_has_healthcheck_on_both_ports() -> None:
    text = DOCKERFILE.read_text()
    assert "HEALTHCHECK" in text
    healthcheck = text[text.index("HEALTHCHECK") :]
    assert ":8080/openapi.json" in healthcheck
    assert ":8501/_stcore/health" in healthcheck
    assert "curl" not in healthcheck


@pytest.mark.unit
def test_dockerfile_ships_pyproject_for_the_version_lookup() -> None:
    assert "COPY pyproject.toml uv.lock README.md /app/" in DOCKERFILE.read_text()
