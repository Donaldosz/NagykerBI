"""Apply the SQL files in sql/ that have not been applied yet.

Files run in name order (001_, 010_, ...), each once, each in its own
transaction, and are recorded in meta.schema_migration with a checksum of
their text. Never edit a file that has been applied — add a new one instead.
Every run checks this first, as Flyway does: if an applied file was edited or
deleted, nothing is applied and the run stops. Line endings and a byte order
mark do not count as an edit (git and editors on Windows change them).

Every command that writes to the database (loader, dbt_run, db_setup,
lookup_users) migrates first, so the check runs there too.

Usage:  python -m tools.migrate
        python -m tools.migrate --accept-changed 012_example.sql
            (only after an edit that changes nothing the database does, e.g. a
            comment: records the file's current text as applied)
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import psycopg

from common.settings import SQL_DIR

# ── Config ──────────────────────────────────────────────────────────────
BOOTSTRAP = """
create schema if not exists meta;
create table if not exists meta.schema_migration (
    filename    text primary key,
    applied_at  timestamptz not null default now()
);
alter table meta.schema_migration add column if not exists checksum text;
"""
MSG_APPLIED = "applied   {name}"
MSG_UP_TO_DATE = "database is up to date ({count} migrations)"
MSG_RECORDED = "recorded the checksums of {count} migration(s) applied before checksums were kept"
MSG_ACCEPTED = "accepted  {name}: its current text is recorded as applied"
MSG_NOT_CHANGED = "nothing to accept: {name} has not changed since it was applied"
MSG_CHANGED = ("Stopped, nothing was applied: {names} changed after being applied. The database ran the "
               "old text, so sql/ no longer describes it.\n"
               "Undo the edit (git checkout -- sql/<file>) and put the change into a new migration. "
               "Only if the edit changes nothing the database does (a comment, spacing), accept it:\n"
               "  python -m tools.migrate --accept-changed <file>")
MSG_MISSING = ("Stopped, nothing was applied: {names} applied to the database but missing from sql/. "
               "An applied migration is never deleted: restore it (git checkout -- sql/<file>).")
MSG_NOT_APPLIED = "--accept-changed {name}: no applied migration has this name (see sql/)."
# ────────────────────────────────────────────────────────────────────────


class MigrationError(SystemExit):
    """An applied migration was edited or deleted. A SystemExit, so every command that migrates first
    stops with the message alone, no traceback."""


def file_text(path: Path) -> str:
    """The text as run: without a byte order mark, with Unix line endings."""
    return path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")


def checksum(path: Path) -> str:
    return hashlib.sha256(file_text(path).encode("utf-8")).hexdigest()


def pending(conn: psycopg.Connection, sql_dir: Path = SQL_DIR) -> list[Path]:
    done = {row[0] for row in conn.execute("select filename from meta.schema_migration")}
    return [p for p in sorted(sql_dir.glob("*.sql")) if p.name not in done]


def verify(conn: psycopg.Connection, sql_dir: Path = SQL_DIR, accept_changed: tuple[str, ...] = (),
           echo: bool = True) -> None:
    """Every applied file is still in sql_dir, unchanged. A file applied before checksums were kept
    gets its current checksum; a file named in accept_changed gets its new one."""
    files = {p.name: p for p in sql_dir.glob("*.sql")}
    recorded = dict(conn.execute("select filename, checksum from meta.schema_migration").fetchall())
    for name in accept_changed:
        if name not in recorded:
            raise MigrationError(MSG_NOT_APPLIED.format(name=name))
    missing = sorted(set(recorded) - set(files))
    if missing:
        raise MigrationError(MSG_MISSING.format(names=", ".join(missing)))
    backfilled, changed = 0, []
    for name in sorted(recorded):
        current = checksum(files[name])
        if recorded[name] == current:
            if name in accept_changed and echo:
                print(MSG_NOT_CHANGED.format(name=name))
            continue
        if recorded[name] is not None and name not in accept_changed:
            changed.append(name)
            continue
        conn.execute("update meta.schema_migration set checksum = %s where filename = %s", (current, name))
        if recorded[name] is None:
            backfilled += 1
        elif echo:
            print(MSG_ACCEPTED.format(name=name))
    if backfilled and echo:
        print(MSG_RECORDED.format(count=backfilled))
    if changed:
        raise MigrationError(MSG_CHANGED.format(names=", ".join(changed)))


def migrate(conn: psycopg.Connection, sql_dir: Path = SQL_DIR, echo: bool = True,
            accept_changed: tuple[str, ...] = ()) -> list[str]:
    with conn.transaction():
        conn.execute(BOOTSTRAP)
        verify(conn, sql_dir, accept_changed, echo)
    applied: list[str] = []
    for path in pending(conn, sql_dir):
        with conn.transaction():
            conn.execute(file_text(path))
            conn.execute("insert into meta.schema_migration (filename, checksum) values (%s, %s)",
                         (path.name, checksum(path)))
        applied.append(path.name)
        if echo:
            print(MSG_APPLIED.format(name=path.name))
    return applied


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Apply the SQL files in sql/ that have not been applied yet.")
    ap.add_argument("--accept-changed", action="append", default=[], metavar="FILE",
                    help="an applied file whose harmless edit (a comment, spacing) is accepted; repeatable")
    args = ap.parse_args(argv)
    with psycopg.connect("", autocommit=True) as conn:   # connection settings from PG* in .env
        migrate(conn, accept_changed=tuple(args.accept_changed))
        total = conn.execute("select count(*) from meta.schema_migration").fetchone()[0]
    print(MSG_UP_TO_DATE.format(count=total))
    return 0


if __name__ == "__main__":
    sys.exit(main())
