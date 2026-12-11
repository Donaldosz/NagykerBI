"""User accounts of the customer lookup, from the command line (the only place they change).

Connects as the database owner (PG* in .env), not as the API: the API may not create or change
accounts, nor delete log rows. The step-by-step runbook is in command-cheatsheet.md, "Customer
lookup accounts".

  create USERNAME --name "Display Name" --role ROLE   new account; prints a temporary password once
  reset-password USERNAME                             new temporary password; logs the user out
  set-role USERNAME ROLE                              logs the user out (the new role applies at login)
  disable USERNAME / enable USERNAME                  disable logs the user out; accounts are never deleted
  revoke-sessions USERNAME                            logs the user out everywhere
  list                                                every account: role, active, last login, sessions
  purge                                               access-log rows older than 12 months, ended sessions

Roles: admin, management, finance (these three see costs and margins), staff. A temporary password
must be changed at the first login; hand it over in person, never by email.
"""
from __future__ import annotations

import argparse
import sys

import psycopg

import common.settings  # noqa: F401  (loads .env)
from api.config import ABSOLUTE_TIMEOUT, IDLE_TIMEOUT, ROLES
from api.security import hash_password, temporary_password
from tools.migrate import migrate

# ── Config ──────────────────────────────────────────────────────────────
LOG_RETENTION = "12 months"          # the approved retention of the access log
MSG_CREATED = "created {username} ({role}). Temporary password, shown only now — hand it over in person:\n  {password}"
MSG_RESET = "new temporary password for {username} (they are logged out) — hand it over in person:\n  {password}"
MSG_DONE = "{action}: {username}"
MSG_NO_USER = "no such user: {username}"
MSG_EXISTS = "user already exists: {username}"
MSG_BAD_USERNAME = "username: 2–40 characters, lower-case letters, digits, '.', '_' or '-', starting with a letter or digit"
MSG_PURGED = "purged {logs} access-log rows older than {retention}, {sessions} ended sessions"
LIST_HEADER = f"{'username':<20} {'name':<28} {'role':<11} {'active':<7} {'temp pw':<8} {'last login':<17} sessions"
# ────────────────────────────────────────────────────────────────────────


def _user_id(conn, username: str) -> int:
    row = conn.execute("select user_id from app.user_account where username = %s", (username,)).fetchone()
    if row is None:
        raise SystemExit(MSG_NO_USER.format(username=username))
    return row[0]


def _logout(conn, user_id: int) -> None:
    conn.execute("delete from app.session where user_id = %s", (user_id,))


def create(conn, username: str, name: str, role: str) -> str:
    """Make an account with a temporary password; returns the password."""
    password = temporary_password()
    try:
        conn.execute("""insert into app.user_account (username, display_name, role, password_hash, must_change_password)
                        values (%s, %s, %s, %s, true)""", (username, name, role, hash_password(password)))
    except psycopg.errors.UniqueViolation:
        raise SystemExit(MSG_EXISTS.format(username=username)) from None
    except psycopg.errors.CheckViolation:
        raise SystemExit(MSG_BAD_USERNAME) from None
    return password


def reset_password(conn, username: str) -> str:
    user_id = _user_id(conn, username)
    password = temporary_password()
    conn.execute("""update app.user_account set password_hash = %s, must_change_password = true,
                    password_changed_at = now() where user_id = %s""", (hash_password(password), user_id))
    _logout(conn, user_id)
    return password


def set_role(conn, username: str, role: str) -> None:
    user_id = _user_id(conn, username)
    conn.execute("update app.user_account set role = %s where user_id = %s", (role, user_id))
    _logout(conn, user_id)


def set_active(conn, username: str, active: bool) -> None:
    user_id = _user_id(conn, username)
    conn.execute("update app.user_account set is_active = %s where user_id = %s", (active, user_id))
    if not active:
        _logout(conn, user_id)


def revoke_sessions(conn, username: str) -> None:
    _logout(conn, _user_id(conn, username))


def purge(conn) -> tuple[int, int]:
    """Delete access-log rows older than LOG_RETENTION and sessions past either timeout."""
    logs = conn.execute(f"delete from app.access_log where at < now() - interval '{LOG_RETENTION}'").rowcount
    sessions = conn.execute("delete from app.session where last_seen_at < now() - %s or created_at < now() - %s",
                            (IDLE_TIMEOUT, ABSOLUTE_TIMEOUT)).rowcount
    return logs, sessions


def list_users(conn) -> list[tuple]:
    return conn.execute("""select u.username, u.display_name, u.role, u.is_active, u.must_change_password,
                                  to_char(u.last_login_at at time zone 'Europe/Budapest', 'YYYY-MM-DD HH24:MI'),
                                  (select count(*) from app.session s where s.user_id = u.user_id)
                           from app.user_account u order by u.username""").fetchall()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.lookup_users", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("create", help="new account with a temporary password")
    p.add_argument("username")
    p.add_argument("--name", required=True, help="display name, e.g. \"Kovács Anna\"")
    p.add_argument("--role", required=True, choices=ROLES)
    sub.add_parser("reset-password", help="new temporary password; logs the user out").add_argument("username")
    p = sub.add_parser("set-role", help="change the role; logs the user out")
    p.add_argument("username")
    p.add_argument("role", choices=ROLES)
    sub.add_parser("disable", help="no more logins; logs the user out").add_argument("username")
    sub.add_parser("enable", help="allow logins again").add_argument("username")
    sub.add_parser("revoke-sessions", help="log the user out everywhere").add_argument("username")
    sub.add_parser("list", help="every account")
    sub.add_parser("purge", help=f"access-log rows older than {LOG_RETENTION}, ended sessions")
    args = parser.parse_args(argv)
    username = getattr(args, "username", "").strip().lower()

    with psycopg.connect("", autocommit=True) as conn:       # as the owner in PG* (.env)
        migrate(conn, echo=False)                            # the app schema comes from 027
        if args.command == "create":
            print(MSG_CREATED.format(username=username, role=args.role,
                                     password=create(conn, username, args.name.strip(), args.role)))
        elif args.command == "reset-password":
            print(MSG_RESET.format(username=username, password=reset_password(conn, username)))
        elif args.command == "set-role":
            set_role(conn, username, args.role)
            print(MSG_DONE.format(action=f"role {args.role}", username=username))
        elif args.command in ("disable", "enable"):
            set_active(conn, username, args.command == "enable")
            print(MSG_DONE.format(action=args.command + "d", username=username))
        elif args.command == "revoke-sessions":
            revoke_sessions(conn, username)
            print(MSG_DONE.format(action="logged out", username=username))
        elif args.command == "list":
            print(LIST_HEADER)
            for name, display, role, active, temp, last, sessions in list_users(conn):
                print(f"{name:<20} {display[:28]:<28} {role:<11} {'yes' if active else 'no':<7} "
                      f"{'yes' if temp else 'no':<8} {last or '-':<17} {sessions}")
        elif args.command == "purge":
            logs, sessions = purge(conn)
            print(MSG_PURGED.format(logs=logs, retention=LOG_RETENTION, sessions=sessions))
    return 0


if __name__ == "__main__":
    sys.exit(main())
