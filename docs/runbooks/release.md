# Release and deploy runbook

Feature PRs target `staging`; `main` is production. Tags are bare versions (`4.4.0`).

## 1. Cut a release (local)

```bash
git switch main
git pull --ff-only
./scripts/release.sh --dry-run   # merge + checks + version preview in a throwaway worktree
./scripts/release.sh             # merge staging into main, ruff, format, lock, unit tests, cz bump, push main + tag
```

The script undoes its own merge on any failure, so it can simply be re-run. It also fast-forwards `staging` onto the bump commit.

Pushing the tag triggers `.github/workflows/test-and-publish.yml`: tests, then multi-arch images `pavelapekhtin/price-driven-switch:<tag>` + `:latest` and `pavelapekhtin/nginx-for-price-driven-switch`. Wait for it to go green before deploying.

The app image is `python:3.11-slim` and installs from the committed `uv.lock` (`uv sync --locked --no-dev`), so it ships the versions CI tested; a stale lock fails the image build. Dependabot proposes base-image patch updates for both dockerfiles.

The app dockerfile is multi-stage: a `node:22` stage (major from `web/.nvmrc`) runs `npm ci && npm run build` in `web/`, and only `web/dist` is copied into the Python image at `/app/web/dist`. FastAPI then serves the new UI on the API port (`:8080/`, SPA fallback for non-API paths; `/api/...`, `/docs` and `/openapi.json` are unchanged, and `GET /` still returns its JSON to non-browser clients). Streamlit keeps running on `:8501` under supervisord. CI's `docker` job builds the image on every PR.

## 2. Deploy (production)

Production never builds anything: it pulls the published image from Docker Hub (`docker-compose.yml` uses `pavelapekhtin/price-driven-switch:latest`). Deploy only on an explicit ask, and never from an agent session.

This repo is public, so the production host name, address and paths are **not** documented here. Keep them in your own `~/.ssh/config` (as an alias) and local notes. On the production host, in the directory holding `docker-compose.yml`:

```bash
docker compose pull
docker compose up -d
docker compose ps
curl -fsS http://localhost:8080/docs >/dev/null && echo api ok     # FastAPI
curl -fsS http://localhost:8501/_stcore/health && echo ui ok        # Streamlit
curl -fsS -H 'Accept: text/html' http://localhost:8080/ | grep -q 'id="app"' && echo web ok   # new UI
docker logs --since 2m setpoint-app
```

The app image has a `HEALTHCHECK` (python probe of `:8080/openapi.json` and `:8501/_stcore/health`, 60 s start period), so `docker compose ps` should show `(healthy)` for `setpoint-app` within about a minute of `up -d`; `(health: starting)` is normal until then and `(unhealthy)` means FastAPI or Streamlit is not answering (read `docker logs`). Check the status before the curl probes.

Confirm the deployed version: `curl -fsS http://localhost:8080/api/ui/status | python3 -c 'import json,sys; print(json.load(sys.stdin)["version"])'` must print the tag you released (the Status page shows it as "Running version", the Settings footer as "Version"). Both come from `pyproject.toml`, which the image copies to `/app` (the project is not installed, so there is no package metadata); `cz bump` is its only writer. `unknown` means the file is missing from the image.

A host whose own reverse proxy owns port 80 reaches the new UI by proxying to `:8080` instead of `:8501`, at the root or at a subpath with the prefix stripped (the UI uses relative asset and API URLs). That switch, and rolling it back, is an operator step outside a release.

The `setpoint-config` volume keeps `settings.toml`, `prices.json` and logs across upgrades.

## 3. Rollback

Pin a previous published tag in `docker-compose.yml` (`image: pavelapekhtin/price-driven-switch:<prev>`), then `docker compose up -d`. Revert the pin once fixed.
