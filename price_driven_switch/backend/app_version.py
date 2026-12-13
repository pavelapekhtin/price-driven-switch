"""The running app's version, read from one place: ``pyproject.toml``.

``cz bump`` is the only writer of that file. The image copies it to ``/app``
(the project itself is not installed, so there is no package metadata there);
the web build reads the same file for the Settings footer. Package metadata is
only a fallback for installed environments.
"""

import tomllib
from functools import lru_cache
from importlib import metadata
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"
UNKNOWN = "unknown"


def read_version(pyproject: Path = PYPROJECT) -> str:
    try:
        with pyproject.open("rb") as file:
            return str(tomllib.load(file)["project"]["version"])
    except (OSError, tomllib.TOMLDecodeError, KeyError):
        pass
    try:
        return metadata.version("price-driven-switch")
    except metadata.PackageNotFoundError:
        return UNKNOWN


@lru_cache(maxsize=1)
def app_version() -> str:
    return read_version()
