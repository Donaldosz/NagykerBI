"""The contract between the API and the lookup's pages: the pages are built against the committed
copy of the API's description (frontend/openapi.json), so that copy must match the API."""
from __future__ import annotations

import json

from tools.export_openapi import DEFAULT_PATH, openapi_spec

# ── Config ──────────────────────────────────────────────────────────────
MSG_STALE = ("frontend/openapi.json no longer matches the API: run python -m tools.export_openapi and "
             "commit the file (the pages' build then shows any page that no longer fits the API)")
# ────────────────────────────────────────────────────────────────────────


def test_the_pages_copy_of_the_api_description_is_current():
    committed = json.loads(DEFAULT_PATH.read_text(encoding="utf-8"))
    assert committed == openapi_spec(), MSG_STALE
