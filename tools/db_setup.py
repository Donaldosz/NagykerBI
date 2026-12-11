"""Set up what the database server needs besides the migrations, with the secrets from .env.

  - metabase_reader, the read-only user Metabase reads the mart with (created by migration 013),
    gets its password: MB_READER_PW.
  - metabase_margin, the read-only user of Metabase's second connection, which reads the margin
    (mart_margin) besides the mart (created by migration 020), gets its password: MB_MARGIN_PW.
  - lookup_api and lookup_api_margin, the read-only users of the customer lookup's API (created by
    migration 026; the first reads lookup, the second also lookup_margin), get theirs:
    LOOKUP_API_PW and LOOKUP_API_MARGIN_PW; lookup_app, the API's user for its accounts,
    sessions and access log (migration 027), LOOKUP_APP_PW.
  - The Metabase application database (MB_DB_DBNAME, default metabase) and its owner (MB_DB_USER,
    default metabase_app, password MB_DB_PW). Metabase keeps its own settings, questions and
    dashboards there.

Safe to run again: it creates what is missing and sets every password from .env each time, so it
is also how a password is changed. It never prints a password.

Usage (from the repo root, with the venv active and Postgres running):
  python -m tools.db_setup
"""
from __future__ import annotations

import os
import sys

import psycopg
from psycopg import sql

import common.settings  # noqa: F401  (loads .env)
from tools.migrate import migrate

# ── Config ──────────────────────────────────────────────────────────────
READER_ROLE = "metabase_reader"                     # created by sql/013_reader_roles.sql
READER_PASSWORD = "MB_READER_PW"
MARGIN_ROLE = "metabase_margin"                     # created by sql/020_margin_roles.sql
MARGIN_PASSWORD = "MB_MARGIN_PW"
LOOKUP_ROLES = {"lookup_api": "LOOKUP_API_PW",            # created by sql/026_lookup_roles.sql
                "lookup_api_margin": "LOOKUP_API_MARGIN_PW",
                "lookup_app": "LOOKUP_APP_PW"}            # created by sql/027_app_schema.sql
APP_DATABASE = ("MB_DB_DBNAME", "metabase")         # .env variable, default
APP_USER = ("MB_DB_USER", "metabase_app")
APP_PASSWORD = "MB_DB_PW"
MSG_MISSING = "{var} is not set in .env. Set it (a long random string), then run again."
MSG_PASSWORD = "password set   {role}"
MSG_CREATED_ROLE = "created role   {role}"
MSG_CREATED_DB = "created database {db} (owner {owner})"
MSG_DB_EXISTS = "database exists {db}"
# ────────────────────────────────────────────────────────────────────────


def setting(var: str, default: str | None = None) -> str:
    value = os.environ.get(var, default)
    if not value:
        raise SystemExit(MSG_MISSING.format(var=var))
    return value


def set_password(conn: psycopg.Connection, role: str, password: str) -> None:
    conn.execute(sql.SQL("alter role {} with login password {}").format(sql.Identifier(role), sql.Literal(password)))
    print(MSG_PASSWORD.format(role=role))


def ensure_role(conn: psycopg.Connection, role: str) -> None:
    if conn.execute("select 1 from pg_roles where rolname = %s", (role,)).fetchone() is None:
        conn.execute(sql.SQL("create role {} login").format(sql.Identifier(role)))
        print(MSG_CREATED_ROLE.format(role=role))


def ensure_database(conn: psycopg.Connection, db: str, owner: str) -> None:
    if conn.execute("select 1 from pg_database where datname = %s", (db,)).fetchone() is None:
        conn.execute(sql.SQL("create database {} owner {}").format(sql.Identifier(db), sql.Identifier(owner)))
        print(MSG_CREATED_DB.format(db=db, owner=owner))
    else:
        print(MSG_DB_EXISTS.format(db=db))


def main() -> int:
    reader_password = setting(READER_PASSWORD)
    margin_password = setting(MARGIN_PASSWORD)
    lookup_passwords = {role: setting(var) for role, var in LOOKUP_ROLES.items()}
    app_db, app_user, app_password = setting(*APP_DATABASE), setting(*APP_USER), setting(APP_PASSWORD)
    try:
        with psycopg.connect("", autocommit=True) as conn:   # as the owner in PG* (.env)
            migrate(conn)                                    # metabase_reader comes from 013, metabase_margin from 020
            set_password(conn, READER_ROLE, reader_password)
            set_password(conn, MARGIN_ROLE, margin_password)
            for role, password in lookup_passwords.items():  # from 026 and 027
                set_password(conn, role, password)
            ensure_role(conn, app_user)
            set_password(conn, app_user, app_password)
            ensure_database(conn, app_db, app_user)
    except psycopg.Error as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
