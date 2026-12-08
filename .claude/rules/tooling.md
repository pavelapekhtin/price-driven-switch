# Tooling and workflow

## Python toolchain

`uv` is the package manager and **`uv.lock` is authoritative**. No poetry.

```bash
uv sync                       # install, dev group included
uv run pytest -m unit         # unit tests
uv run pytest                 # everything (integration/acceptance mock Tibber)
uv run ruff check             # lint
uv run ruff format            # format
uv run cz bump --dry-run      # preview next SemVer version
```

- Python target is **3.11**. `.python-version` (tracked, `3.11`) pins it; it was once gitignored, so fresh clones and worktrees silently got the newest installed CPython (3.12.8). If `uv run` still picks another interpreter, run `uv python install 3.11` and `rm -rf .venv && uv sync`. Ruff `target-version = "py311"`.
- Config: `pyproject.toml` (ruff, commitizen), `pytest.ini` (markers `unit`/`integration`/`e2e`/`failing`). `make help` lists shortcuts.
- CI: `.github/workflows/ci.yml` runs `uv sync --locked` → ruff check → ruff format --check → full `uv run pytest` (unit, integration, acceptance, frontend; all mock Tibber) on push/PR to `staging` and `main`; a parallel `web` job runs `npm ci` → `npm run check` → `npm test` → `npm run build` in `web/` (Node from `web/.nvmrc`) and fails if the build output contains a hostname or IP. An `openapi-drift` job regenerates `web/openapi.json` (`uv run python scripts/export_openapi.py`) and `web/src/api/schema.d.ts` (`cd web && npm run gen:api`) and fails on any git diff; after changing an `/api/ui/` model, run both and commit the result. `test-and-publish.yml` builds the Docker images on tag push.
- A `cz bump` rewrites `project.version` but not `uv.lock`; `scripts/release.sh` re-locks into the bump commit.
- **Offline sandboxes:** `uv run` re-resolves against PyPI and hangs when there is no network. Use `uv run --offline` (or `--frozen`) in agent sessions.
- Baseline counts (ruff errors, test totals) are not recorded here yet; measure on a clean tree and record them on the first card that touches CI.

## Task source and lifecycle

Kanban cards live in `~/mainvault/05_Kanban/pds_cards/` (see `.claude/skills/pds-kanban/SKILL.md`). Statuses: Backlog → Todo → In Progress → In Review → Done (+ Canceled/Duplicate). In Progress on `/start-card`; In Review on `/pr-open`; Done when the work is on `main` (via `/release`).

## Never hit live services from tests

The Tibber token lives in `.env` / `settings.toml`. Tests mock `TibberConnection` and `TibberRealtimeConnection`; nothing in an agent session may subscribe to or query the live Tibber API.
