"""Who is asking, and may they: sessions, throttling, the request limit and the CSRF check.

Every route but login and health depends on current_user (most on require_user), so a new route is
closed until it is opened on purpose; tests/test_api.py checks every registered route.

  current_user     a valid session (the cookie's token, not expired, active user) → User; else 401
  require_user     … and no temporary password left to change (403 password_change_required)
  require_margin   … and a role that sees costs and margins (403 forbidden)
  check_origin     a state-changing request (login, logout, password) from one of our own pages:
                   the custom header (which a form on another site cannot send) and the Origin
"""
from __future__ import annotations

import ipaddress
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request

from api.config import (ABSOLUTE_TIMEOUT, CSRF_HEADER, CSRF_VALUE, IDLE_TIMEOUT, LAST_SEEN_EVERY, LOGIN_FAILURES_PER_ACCOUNT,
                        LOGIN_FAILURES_PER_IP, LOGIN_WINDOW, MARGIN_ROLES, SESSION_COOKIE, Settings)
from api.db import Pools
from api.security import token_hash


@dataclass(frozen=True)
class User:
    user_id: int
    username: str
    display_name: str
    role: str
    must_change_password: bool
    token_hash: bytes

    @property
    def sees_margin(self) -> bool:
        return self.role in MARGIN_ROLES


class RateLimiter:
    """Requests per user per clock minute, in memory: right for the one API process (see the README,
    "Synchronous API"); several processes would need the count in the database."""

    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self._lock = threading.Lock()
        self._minute = None
        self._counts: dict[int, int] = {}

    def allow(self, user_id: int, now: datetime) -> bool:
        minute = int(now.timestamp() // 60)
        with self._lock:
            if minute != self._minute:
                self._minute, self._counts = minute, {}
            self._counts[user_id] = self._counts.get(user_id, 0) + 1
            return self._counts[user_id] <= self.per_minute


def settings(request: Request) -> Settings:
    return request.app.state.settings


def pools(request: Request) -> Pools:
    return request.app.state.pools


def client_ip(request: Request) -> str | None:
    """The caller's address, if it is one (the test client's is a name). Behind Caddy it is Caddy's
    unless uvicorn trusts its forwarded header (README, "Before production")."""
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:
        return None


def log_access(request: Request, user_id: int | None, action: str, object_key: str | None = None) -> None:
    with pools(request).connection("app") as conn:
        conn.execute("insert into app.access_log (at, user_id, action, object_key, ip) values (%s, %s, %s, %s, %s)",
                     (settings(request).clock(), user_id, action, object_key, client_ip(request)))


def login_blocked(conn, request: Request, user_id: int | None) -> bool:
    """Too many failed logins lately: LOGIN_FAILURES_PER_IP from this address, or
    LOGIN_FAILURES_PER_ACCOUNT for this account since its last successful login."""
    since = settings(request).clock() - LOGIN_WINDOW
    ip = client_ip(request)
    if ip is not None and conn.execute(
            "select count(*) as n from app.access_log where action = 'login_failed' and ip = %s and at > %s",
            (ip, since)).fetchone()["n"] >= LOGIN_FAILURES_PER_IP:
        return True
    if user_id is not None and conn.execute(
            """select count(*) as n from app.access_log
               where action = 'login_failed' and user_id = %(u)s and at > %(since)s
                 and at > coalesce((select max(at) from app.access_log
                                    where action = 'login_ok' and user_id = %(u)s), '-infinity')""",
            {"u": user_id, "since": since}).fetchone()["n"] >= LOGIN_FAILURES_PER_ACCOUNT:
        return True
    return False


def current_user(request: Request) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise HTTPException(401, "not_logged_in")
    hashed, now = token_hash(token), settings(request).clock()
    with pools(request).connection("app") as conn:
        row = conn.execute("""select s.created_at, s.last_seen_at, u.user_id, u.username, u.display_name, u.role,
                                     u.must_change_password, u.is_active
                              from app.session s join app.user_account u using (user_id)
                              where s.token_hash = %s""", (hashed,)).fetchone()
        if row is None:
            raise HTTPException(401, "not_logged_in")
        if not row["is_active"] or now - row["last_seen_at"] > IDLE_TIMEOUT or now - row["created_at"] > ABSOLUTE_TIMEOUT:
            conn.execute("delete from app.session where token_hash = %s", (hashed,))
            raise HTTPException(401, "session_expired")
        if now - row["last_seen_at"] >= LAST_SEEN_EVERY:
            conn.execute("update app.session set last_seen_at = %s where token_hash = %s", (now, hashed))
    if not request.app.state.limiter.allow(row["user_id"], now):
        raise HTTPException(429, "rate_limited")
    return User(row["user_id"], row["username"], row["display_name"], row["role"], row["must_change_password"], hashed)


def require_user(user: Annotated[User, Depends(current_user)]) -> User:
    if user.must_change_password:
        raise HTTPException(403, "password_change_required")
    return user


def require_margin(user: Annotated[User, Depends(require_user)]) -> User:
    if not user.sees_margin:
        raise HTTPException(403, "forbidden")
    return user


def check_origin(request: Request,
                 requested_with: Annotated[str | None, Header(
                     alias=CSRF_HEADER, description=f"Must be {CSRF_VALUE}: proves the request comes from our own pages")]
                 = None) -> None:
    origin = (request.headers.get("origin") or "").rstrip("/")
    if requested_with != CSRF_VALUE or origin not in settings(request).origins:
        raise HTTPException(403, "csrf")
