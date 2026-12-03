"""Test setup.

1. If pytest is launched from the base Python (e.g. the quality gate runs plain `pytest`), make the dev venv's
   packages importable. Both use the same Python 3.13 build, so the binary wheels are compatible.
   site.addsitedir also processes .pth files (needed by pywin32 and the project's agent path).
2. Live tests inject real input or need the game. They only run when TYG_LIVE=1 is set (during an agreed bot window).
"""

import os
import site
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_DEV_SITE = _ROOT / ".venv-dev" / "Lib" / "site-packages"
if Path(sys.prefix).resolve() != (_ROOT / ".venv-dev").resolve() and _DEV_SITE.is_dir():
    site.addsitedir(str(_DEV_SITE))

import pytest  # noqa: E402


def pytest_collection_modifyitems(config, items):
    if os.environ.get("TYG_LIVE") == "1":
        return
    skip = pytest.mark.skip(reason="live test: set TYG_LIVE=1 during a bot window")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)
