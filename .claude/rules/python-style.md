---
paths:
  - "price_driven_switch/**/*.py"
  - "tests/**/*.py"
---

# Python style

- Python 3.11. Type-annotate public functions (ruff `ANN`); use `X | None`, builtin generics.
- `ruff` is the single linter and formatter (line length 88). Don't add pylint/black/isort configs.
- Log with `loguru`, not `print`; decisions go through `backend/logging_utils.py`.
- Keep Streamlit code in `frontend/`; the FastAPI app and backend must not import from it.
- Keep diffs minimal; don't rename public names as drive-by cleanups.
