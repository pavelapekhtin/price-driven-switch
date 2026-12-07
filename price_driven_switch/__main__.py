"""Legacy entry point; the app lives in `price_driven_switch.api.main`.

`price_driven_switch.__main__:app` keeps resolving for existing deployments.
"""

import uvicorn

from price_driven_switch.api.main import app

__all__ = ["app"]

if __name__ == "__main__":
    uvicorn.run("price_driven_switch.api.main:app", port=8080)
