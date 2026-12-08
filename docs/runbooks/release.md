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

## 2. Deploy (production)

Production never builds anything: it pulls the published image from Docker Hub (`docker-compose.yml` uses `pavelapekhtin/price-driven-switch:latest`). Deploy only on an explicit ask, and never from an agent session.

This repo is public, so the production host name, address and paths are **not** documented here. Keep them in your own `~/.ssh/config` (as an alias) and local notes. On the production host, in the directory holding `docker-compose.yml`:

```bash
docker compose pull
docker compose up -d
docker compose ps
curl -fsS http://localhost:8080/docs >/dev/null && echo api ok     # FastAPI
curl -fsS http://localhost:8501/_stcore/health && echo ui ok        # Streamlit
docker logs --since 2m setpoint-app
```

The `setpoint-config` volume keeps `settings.toml`, `prices.json` and logs across upgrades.

## 3. Rollback

Pin a previous published tag in `docker-compose.yml` (`image: pavelapekhtin/price-driven-switch:<prev>`), then `docker compose up -d`. Revert the pin once fixed.
