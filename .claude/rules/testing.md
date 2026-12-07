---
paths:
  - "price_driven_switch/**"
  - "tests/**"
---

# Testing rules

Write the failing test first, then the minimum code, then refactor.

1. **Red** — `uv run pytest tests/unit/test_x.py::test_name -x` fails for the right reason (assertion, not import error).
2. **Green** — minimum implementation.
3. **Refactor** with the test green.
4. Before commit: `uv run pytest -m unit` at least; the full suite when touching `backend/tibber_connection.py` or the FastAPI app.

Layout: `tests/unit/` (pure logic: `switch_logic`, `prices`, `configuration`, `grid_rent`, `price_file`), `tests/integration/` (logic + fixtures, no network), `tests/acceptance/` (FastAPI via `httpx`), `tests/frontend/` (Streamlit helpers). Fixtures in `tests/fixtures/`; use `freezegun` for time-dependent price logic. Mark tests `@pytest.mark.unit` etc. — markers are for local selection only; CI runs the full suite (`uv run pytest`).

Never call the live Tibber API; `tests/integration/try_tibber.py` is a manual scratch script, not part of the suite.
