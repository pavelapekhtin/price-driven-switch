# AGENTS.md

Agent context lives in versioned files, not chat history. Start every thread by reading `./.rules`.

## Starting a kanban card

Cards live **outside the repo**, one frontmatter note each in `~/mainvault/05_Kanban/pds_cards/` (rendered by `05_Kanban/Price Driven Switch.base`), addressed by ref `PDS-###`. Config: `kanban.toml`; MCP server: `pds-kanban` (`.mcp.json`).

- Pull from **Todo**; Backlog only when asked.
- `/start-card` (no arg → picker; or `PDS-###` / title fragment) moves the card to In Progress and creates a `pds-<n>-<kebab-title>` branch off `staging`.
- Open PRs with `/pr-open` only. PRs target `staging`.
- Card frontmatter is the source of truth; the body holds long-form notes. Procedures: `.claude/skills/pds-kanban/SKILL.md`.

## What this is

A small service that exposes on/off states per appliance over HTTP (`GET`) based on the current Tibber power price, optionally limited by a power-draw budget from the Tibber realtime (websocket) subscription. Open source; the author runs it at home.

## Code map

Single package `price_driven_switch/`.

| Path | Holds |
|---|---|
| `api/main.py` | FastAPI app (`:8080`, supervisord target `price_driven_switch.api.main:app`): lifespan starts the Tibber realtime subscription and the consumption-history task (`api/history_task.py`) and builds `AppState`. `api/web_app.py` serves the built `web/dist` (path from `PDS_WEB_DIST`) with an SPA fallback, registered last so no API route is shadowed; `GET /` returns `index.html` only to browsers (Accept: text/html), JSON otherwise. |
| `api/routers/` | `switches.py` (`/api/`, `/previous_setpoints`), `appliances.py` (`/appliances`, `/appliance/{name}`), `meta.py` (`/`, `/subscription_info`). UI API for the new frontend under `/api/ui/` (polled, no websocket): `ui_prices.py` (`/prices`), `ui_schedule.py` (`/schedule`, `POST /schedule/preview`), `ui_settings.py` (`/settings/...`), `ui_status.py` (`/status`), `ui_logs.py` (`/logs`), `ui_history.py` (`/history/...`, read-only), `ui_capacity.py` (`/capacity`, read-only), `ui_overrides.py` (`/overrides/{name}`, `PUT /overrides/{name}/{day}/{hour}`, `DELETE /overrides/{name}/{day}`). |
| `api/services.py`, `dependencies.py`, `state.py`, `schemas.py`, `logging_setup.py` | Switch-state computation and power limiting (also records last decision time and limiting event); FastAPI deps (settings re-read per request, `AppState`, Tibber); per-process `AppState`; pydantic response models; loguru sinks (`logs/fast_api.log`). |
| `api/ui_services.py`, `ui_schemas.py`, `log_reader.py` | UI API: price split, schedule computed on request, settings writes via `save_settings_now`, status, log parsing; typed snake_case models for the TypeScript client. Never returns the Tibber token. |
| `__main__.py` | Thin legacy shim re-exporting `app` from `api/main.py`. |
| `backend/configuration.py` | Loads/saves `config/settings.toml` (setpoints, appliances, max power, token → `TIBBER_TOKEN`). |
| `backend/prices.py`, `price_file.py` | Price data model and the `config/prices.json` cache; tomorrow's prices are fetched after 13:20 (`TOMORROW_REFRESH_TIME`). |
| `backend/switch_logic.py` | `set_price_only_based_states` (per appliance `Mode`: `price_limit` Setpoint rule, or `cheapest_hours` via the scheduler), `limit_power` (power-reserve feedback loop, trims both modes). `plan_appliances` is the one planner the switches, `/api/ui/schedule` and the preview share: `plan_day` per appliance, or the joint schedule when the global `Stagger` setting is on (default off). |
| `backend/overrides.py` | Manual hour overrides in `config/overrides.json` (appliance → date → price-list position → on/off; never in settings.toml); past dates pruned, corrupt file read as empty. Applied after the mode's rule, before `limit_power` (power limiting wins). |
| `backend/scheduler.py` | Pure cheapest-hours scheduler: N hours of one calendar day, spread as a max-gap limit, solved exactly by DP; preview summary numbers. `stagger_schedules` (PDS-092): joint schedule of all cheapest_hours appliances (highest Priority first, overlap above the cap MaxPower - BaselineKw penalised within StaggerTolerance x the day's price range), reports moved hours and `over_cap`. |
| `backend/history_store.py`, `history_stats.py`, `history_recorder.py`, `consumption.py` | Consumption history (PDS-039) in `config/history.sqlite3` (stdlib sqlite3, config volume, gitignored): hours keyed by UTC start instant (never the clock hour; 23/25-hour DST days safe), idempotent upserts. `consumption.py` pages Tibber `consumption(resolution: HOURLY, last: 744, before:)` with its own query (pytibber drops the cursor); `history_recorder.py` collects per-hour appliance decisions (fed by `api/services.record_decision`) and fresh realtime max/mean, flushed when the hour changes, plus a daily sync and retention prune (`Settings.HistoryRecording`, `HistoryRetentionMonths`, default on / 13). `history_stats.py`: pure weekday-by-hour profile (median, p90, p95, max, local time), baseline (whole-home minus nominal kW of appliances that were on), monthly top peaks. Background task: `api/history_task.py`; read-only API: `api/routers/ui_history.py` (`/history/status`, `/history/profile`, `/history/peaks`) with `api/history_services.py`, `history_schemas.py`. |
| `backend/tibber_connection.py` | Tibber REST + realtime subscription (`TibberRealtimeConnection`). |
| `backend/grid_rent.py` | Grid-rent (nettleie) cost on top of spot price. |
| `backend/capacity.py`, `api/capacity_services.py` | Capacity tariff (kapasitetsledd, PDS-050): `Settings.Capacity` (dated `Periods` of steps `UpToKw`/`PricePerMonth`, `Peaks`, `OnePerDay`; seeded with BKK 2026 and 2027) and pure functions (day peaks, top-N average, step with the upper bound inclusive in the lower step, headroom, free level, hour projection). `capacity_services.py` reads month-to-date hours from the history store (consumption, else the realtime mean) plus the running hour from `HourRecorder`. `ProtectCapacityStep` (default off) with `MarginKw` caps `limit_power` and the stagger target at min(MaxPower, budget), budget = max(step bound - margin, free level): never below the level today can reach without raising the month's peak average, held for the whole hour so appliances do not flap. Tomorrow's schedule and preview get tomorrow's step bound - margin with no free level (`tomorrow_stagger_soft_cap`, PDS-102). Read-only `/api/ui/capacity`. |
| `backend/day_hours.py` | Hours of a local day as Tibber lists them (23/25 on DST days): `hour_index` is the current hour's position in the day's price list, never `datetime.now().hour`; `hour_starts` / `clock_hours` map positions back to local clock time (night windows, grid rent, UI hour starts); zone from `Settings.Timezone`. |
| `backend/app_version.py` | The running version: `pyproject.toml` (copied into the image), else package metadata, else `unknown`; exposed as `version` in `/api/ui/status`. |
| `backend/logging_utils.py` | Structured switch-decision logging. |
| `frontend/` | Streamlit UI (`:8501`): `1_📊_Dashboard.py`, `pages/` Settings and Status, helpers in `st_functions.py`. |
| `config/supervisord.conf` | Runs uvicorn and streamlit in one container. |
| `nginx/` | Reverse proxy image (port 80). |
| `tests/` | `unit/`, `integration/`, `acceptance/`, `frontend/`; fixtures in `tests/fixtures/`. |

Outside the package:

| Path | Holds |
|---|---|
| `web/` | New frontend (replaces Streamlit at the PDS-034 cutover): Svelte 5 (runes only) + Vite SPA in TypeScript, npm, Node 22 (`web/.nvmrc`). `src/App.svelte` shell with a hash router (`router.ts`: `#/`, `#/settings`, `#/status`, `#/usage`, `#/appliance/<name>`); `theme.ts` (system / light / dark, stored under `pds-theme`); `strings.ts` holds every UI string; `styles/tokens.css` is a copy of `docs/design/tokens.css` (a test keeps them equal); `api/client.ts` typed client over page-relative `api/ui/` (no leading slash; with Vite `base: './'` the app works behind a proxy subpath, `src/subpath.test.ts`), types in `api/schema.d.ts` generated from `web/openapi.json`. `pages/Dashboard.svelte` is the `#/` page (price source, price now, power budget, hour chart, appliances now; polls `/api/ui/status` every 10 s while visible, refetches prices on the hour and after ~13:30) with its pure helpers in `domain/dashboard.ts`; the current hour is found by `HourPrice.start` in `domain/currentHour.ts` (23/25-hour DST days), never by `getHours()`. Pages in `src/pages/` (`Status.svelte`: connections, power, appliance states with reasons, logs; polls every 10 s only while the tab is visible via `domain/poll.ts`); `pages/Usage.svelte` is the `#/usage` page: first the capacity card (`pages/usage/CapacityCard.svelte`, `GET /api/ui/capacity` every 60 s while visible: step chip, gauge, headroom both ways and peaks; prices always from the tariff in force, helpers in `domain/capacity.ts`), then the consumption history (`pages/usage/HistorySection.svelte`, PDS-097): a weekday-by-hour heatmap (`HeatmapCard.svelte`, `/history/profile`; Busy / 90 d / Whole home by default; transposed on phones; roving-tabindex grid) and "Peaks by month" (`PeaksCard.svelte`, `/history/peaks`), coloured with `--heat-1..5` by bins from the tariff's step bounds in `/api/ui/capacity` `steps` (fallback 2/5/10/15 kW, a value on a bound in the lower bin; helpers in `domain/heatmap.ts`), plus off / backfill (status polled every 10 s until the first sync) / few-days states; the Dashboard shows the same step as a strip linking there, hidden without a capacity tariff. `pages/Appliance.svelte` is the appliance settings screen (autosaves via `PUT /settings/appliances/{name}`, preview from `POST /schedule/preview`; draft helpers in `domain/applianceDraft.ts`; tap an hour in the preview to force it on or off via `/overrides/...`, helpers in `domain/overrides.ts`; 44px previous / next hour buttons step the chosen hour). `components/ui/HourChart.svelte` is one tab stop with a roving tabindex over its hour buttons (arrow keys, Home / End; `domain/roving.ts`). Vitest tests sit next to the code (`*.test.ts`) and run under `TZ=Europe/Oslo` (set in `vite.config.ts`). Accessibility: each page test (and `HourChart` with 12 appliances) runs axe-core through `src/axe.ts` (WCAG A/AA rules, mocked API; colour contrast off because jsdom has no layout), and `styles/contrast.test.ts` checks the token pairs from `tokens.css` (text 4.5:1, control outlines 3:1, both themes). Dev server proxies `/api` to `:8080`. The Docker image builds it in a Node stage and FastAPI serves `web/dist` on `:8080` (`api/web_app.py`). |
| `web/src/pages/Settings.svelte`, `web/src/pages/settings/` | Settings page (`#/settings`): one card per section (appliances, power limit, stagger, price, grid-rent tariff periods, capacity step, history, Tibber token), each saving automatically through `domain/saveQueue.ts` (debounced, one save in flight); tariff period rules in `domain/tariff.ts`. The capacity card (`PUT /api/ui/settings/capacity`) edits only protection and the margin, kept below the lowest capacity step bound (`domain/capacitySettings.ts`); the history card (`PUT /api/ui/settings/history`) edits recording and retention (1-36 months). The version in its footer is `pyproject.toml`'s, injected by `vite.config.ts` as `__APP_VERSION__`. |
| `scripts/export_openapi.py` | Dumps the FastAPI OpenAPI schema to `web/openapi.json`; rerun it and `npm run gen:api` after changing an `/api/ui/` model. |

## Commands

```bash
uv sync                      # install (dev group included)
uv run pytest -m unit        # unit tests
uv run ruff check && uv run ruff format --check
uv run cz bump --dry-run     # preview next version
make help                    # the same, as targets

# web/ (Node 22, npm; run inside web/)
npm ci                       # install from package-lock.json
npm run dev                  # Vite dev server, proxies /api to :8080
npm run check                # svelte-check (types)
npm test                     # Vitest
npm run build                # static build into web/dist
uv run python scripts/export_openapi.py && npm run gen:api   # refresh API types
```

## Release and deploy

- Versioning: Conventional Commits → `uv run cz bump` rewrites `CHANGELOG.md` and `project.version`; tags are **bare versions** (`4.4.0`). Never hand-edit either.
- `./scripts/release.sh` merges `staging` → `main`, checks, bumps, pushes the tag. CI (`test-and-publish.yml`) then builds and pushes `pavelapekhtin/price-driven-switch` and the nginx image to Docker Hub.
- Production pulls the published image from Docker Hub (`docker-compose.yml`, `:latest`); it never builds. Deploy = `docker compose pull && docker compose up -d` on the host. Runbook: `docs/runbooks/release.md`. Agents never touch the production host.
- **Public repo:** never commit hostnames, IPs, tokens or `.env` values; cards and personal paths stay in the vault.
