"""Serve the built web/ app (Svelte SPA) from the FastAPI process.

The Docker image copies `web/dist` to `/app/web/dist`; `PDS_WEB_DIST` overrides
the location (tests point it at a fixture build). Without a build nothing is
mounted and the API behaves exactly as before.

Routing rules:
- Every API route is registered before the catch-all, so it always wins.
- `GET /` keeps its JSON payload for API clients; a browser (Accept: text/html)
  gets `index.html` instead (see `routers/meta.py`).
- Any other GET path is a file of the build if one exists, else `index.html`
  (SPA fallback). Paths under `api/` and FastAPI's docs never fall back: they
  return the usual 404.
- The build uses relative asset URLs and hash routing, so it also works behind
  a reverse proxy that strips a subpath prefix.
"""

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from loguru import logger

WEB_DIST_ENV = "PDS_WEB_DIST"
DEFAULT_WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"

# First path segments that belong to the API or FastAPI itself.
RESERVED_PREFIXES = ("api", "docs", "redoc", "openapi.json")


def web_dist() -> Path:
    return Path(os.environ.get(WEB_DIST_ENV) or DEFAULT_WEB_DIST)


def index_file(app: FastAPI) -> Path | None:
    """The build's index.html, or None when no build is served."""
    return getattr(app.state, "web_index", None)


def wants_html(request: Request) -> bool:
    return "text/html" in request.headers.get("accept", "")


def _is_reserved(path: str) -> bool:
    first = path.split("/", 1)[0]
    return first in RESERVED_PREFIXES


def mount_web(app: FastAPI, dist: Path) -> None:
    """Serve `dist` with an SPA fallback. Call after every API router."""
    root = dist.resolve()
    index = root / "index.html"
    if not index.is_file():
        logger.info(f"No web build at {root}; the new UI is not served")
        return
    app.state.web_index = index

    @app.api_route(
        "/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False
    )
    async def web_files(full_path: str) -> FileResponse:
        if _is_reserved(full_path):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (root / full_path).resolve()
        if candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)
        return FileResponse(index)
