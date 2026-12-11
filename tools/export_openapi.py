"""Write the API's OpenAPI description (every endpoint, parameter, response field and type) to a
JSON file. Generated from the code, so it always matches it; needs no database and no password.

The default target, frontend/openapi.json, is committed: the lookup's pages generate their TypeScript
types from it when they are built, so a page that reads a field the API does not send fails the build.
After changing the API, run this and commit the file; tests/test_openapi.py fails until you do.

Usage: python -m tools.export_openapi [path]      (default frontend/openapi.json)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from api.config import DB_USERS, Settings
from api.main import create_app
from common.settings import REPO_ROOT

# ── Config ──────────────────────────────────────────────────────────────
DEFAULT_PATH = REPO_ROOT / "frontend" / "openapi.json"
MSG_WRITTEN = "OpenAPI description written to {path} ({paths} paths)"
# ────────────────────────────────────────────────────────────────────────


def openapi_spec() -> dict:
    """The API's description as FastAPI generates it (the pools are never opened)."""
    return create_app(Settings(dsn={name: "" for name in DB_USERS})).openapi()


def main(argv: list[str]) -> int:
    target = Path(argv[0]) if argv else DEFAULT_PATH
    spec = openapi_spec()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(MSG_WRITTEN.format(path=target, paths=len(spec.get("paths", {}))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
