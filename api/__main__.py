"""Run the API: python -m api (settings from .env; README, "The customer lookup").

On this machine it listens on 127.0.0.1 and sees each caller directly. In Docker (docker-compose.yml)
it listens inside the Compose network behind Caddy, and API_FORWARDED_ALLOW_IPS tells uvicorn to take
the caller's address from Caddy's X-Forwarded-For header; without it every request would seem to come
from Caddy, the access log would lose the addresses, and the login limit per address would make
everyone wait after 30 failed logins from anyone.
"""
from __future__ import annotations

import logging
import os

import uvicorn

import common.settings  # noqa: F401  (loads .env)

# ── Config ──────────────────────────────────────────────────────────────
HOST = os.environ.get("API_HOST", "127.0.0.1")     # never 0.0.0.0 on a machine reachable from outside
PORT = int(os.environ.get("API_PORT", "8000"))
# addresses whose X-Forwarded-For is believed; empty: no proxy in front, the socket's address counts
FORWARDED_ALLOW_IPS = os.environ.get("API_FORWARDED_ALLOW_IPS", "").strip()
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
# ────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    # one process (README, "Synchronous API"); uvicorn's access log is off: it would print the
    # query string, and a search can be a name — api.main logs each request without it
    uvicorn.run("api.main:create_app", factory=True, host=HOST, port=PORT, workers=1, access_log=False,
                proxy_headers=bool(FORWARDED_ALLOW_IPS), forwarded_allow_ips=FORWARDED_ALLOW_IPS or None)
