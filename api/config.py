"""Settings of the customer lookup's API.

The defaults below are the approved rules (claude docs: vevoi-lekerdezo). The database passwords and
the deployment-specific values come from .env (see .env.example); everything else can be overridden
there too, but should not need to be.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable

from psycopg.conninfo import make_conninfo

import common.settings  # noqa: F401  (loads .env)

# ── Config ──────────────────────────────────────────────────────────────
# without API_ORIGINS: the API alone, Caddy in Docker on this machine, Vite's development server
DEV_ORIGINS = ("http://localhost:8000", "http://127.0.0.1:8000", "http://localhost:8080", "http://localhost:5173")
SESSION_COOKIE = "__Host-lookup_session"   # __Host-: only over https, for this host and path /
CSRF_HEADER = "X-Requested-With"           # every login, logout and password change must send it
CSRF_VALUE = "bi-lookup"
IDLE_TIMEOUT = timedelta(minutes=30)
ABSOLUTE_TIMEOUT = timedelta(hours=10)
LAST_SEEN_EVERY = timedelta(minutes=1)     # write a session's "last seen" at most this often
RATE_LIMIT_PER_MINUTE = 120                # requests per user per minute (API_RATE_LIMIT overrides)
LOGIN_WINDOW = timedelta(minutes=15)
LOGIN_FAILURES_PER_ACCOUNT = 10            # failed logins within the window → the account waits
LOGIN_FAILURES_PER_IP = 30                 # … from one address → the address waits
PASSWORD_MIN, PASSWORD_MAX = 15, 128       # NIST SP 800-63B-4: at least 15 for a password alone
PASSWORD_MIN_DISTINCT = 4                  # "aaaaaaaaaaaaaaa" and "abababababababab" are refused
PASSWORD_BLOCKED_WORDS = ("password", "jelszo", "jelszó", "qwerty", "123456", "admin")
SEARCH_MIN, SEARCH_MAX = 2, 100            # characters of a search
SEARCH_LIMIT = 20                          # hits per search
PAGE_SIZE, PAGE_SIZE_MAX = 25, 100         # invoices per page
POOL_SIZE = 5                              # connections per database user
POOL_TIMEOUT = 5.0                         # seconds to wait for a free connection, then 503
MARGIN_ROLES = frozenset({"admin", "management", "finance"})   # read lookup_margin
ROLES = ("admin", "management", "finance", "staff")
# database users (sql/026, sql/027) and the .env variables of their passwords
DB_USERS = {"data": ("lookup_api", "LOOKUP_API_PW"),
            "data_margin": ("lookup_api_margin", "LOOKUP_API_MARGIN_PW"),
            "app": ("lookup_app", "LOOKUP_APP_PW")}
MSG_MISSING = "{var} is not set in .env. Set it, then run python -m tools.db_setup."
# ────────────────────────────────────────────────────────────────────────


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Settings:
    """Everything the API needs. from_env() for running it; the tests build their own."""
    dsn: dict[str, str]                           # pool name → libpq connection string
    origins: tuple[str, ...] = DEV_ORIGINS
    dev: bool = False
    rate_limit: int = RATE_LIMIT_PER_MINUTE
    blocked_words: tuple[str, ...] = PASSWORD_BLOCKED_WORDS
    clock: Callable[[], datetime] = field(default=utc_now)

    @classmethod
    def from_env(cls) -> Settings:
        """Settings from .env. The host, port and database come from PG* like every other tool;
        user and password are the API's own."""
        dsn = {}
        for pool, (user, var) in DB_USERS.items():
            password = os.environ.get(var)
            if not password:
                raise SystemExit(MSG_MISSING.format(var=var))
            dsn[pool] = make_conninfo("", user=user, password=password)
        origins = tuple(o.strip().rstrip("/") for o in os.environ.get("API_ORIGINS", "").split(",") if o.strip())
        extra_words = tuple(w.strip().lower() for w in os.environ.get("API_PASSWORD_BLOCKED_WORDS", "").split(",")
                            if w.strip())
        return cls(dsn=dsn,
                   origins=origins or DEV_ORIGINS,
                   dev=os.environ.get("API_DEV", "").lower() == "true",
                   rate_limit=int(os.environ.get("API_RATE_LIMIT", RATE_LIMIT_PER_MINUTE)),
                   blocked_words=PASSWORD_BLOCKED_WORDS + extra_words)
