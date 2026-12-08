"""Write the FastAPI OpenAPI schema to a JSON file for the web/ client.

The Svelte frontend generates its API types from this file
(`npm run gen:api` in web/). Re-run both after changing an /api/ui/ model:

    uv run python scripts/export_openapi.py
    cd web && npm run gen:api

Importing the app does not start the Tibber subscription (that happens in the
lifespan), so this never touches the network.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "web" / "openapi.json"


def export_openapi(out: Path = DEFAULT_OUT) -> None:
    """Dump the app's OpenAPI schema to `out` as stable, sorted JSON."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from price_driven_switch.api.main import app

    schema = app.openapi()
    out.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    export_openapi(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT)
