"""Print the warnings and failures of a recorded dbt run, explained, as tools/dbt_run.py printed them.

Every test that warned, failed or errored is shown with what it means, what to do and the first
rows it returned (meta.dbt_result); models that failed are shown with dbt's message.

Usage (from the repo root, with the venv active):
  python -m tools.dbt_warnings              # the latest dbt run
  python -m tools.dbt_warnings 42           # run 42
  python -m tools.dbt_warnings --list       # the latest dbt runs, with their warnings and failures
"""
from __future__ import annotations

import sys

import psycopg
from psycopg.rows import dict_row

from common.settings import LOCAL_TZ   # importing it loads .env: the PG* connection settings
from tools.dbt_run import COMPONENT, describe, short_name

# ── Config ──────────────────────────────────────────────────────────────
LIST_RUNS = 20                      # runs shown by --list
SHOWN = ("warn", "fail", "error")
SELECT_RUN = """
    select run_id, started_at, finished_at, status, message
    from meta.pipeline_run
    where component = %(component)s and (%(run_id)s::bigint is null or run_id = %(run_id)s)
    order by run_id desc
    limit 1
"""
SELECT_RESULTS = """
    select unique_id, resource_type, status, failures, message, explanation, action, sample
    from meta.dbt_result
    where run_id = %(run_id)s and status = any(%(shown)s)
    order by case status when 'error' then 0 when 'fail' then 1 else 2 end, resource_type, unique_id
"""
SELECT_RUNS = """
    select r.run_id, r.started_at, r.status,
           count(*) filter (where d.status = 'warn')            as warnings,
           count(*) filter (where d.status in ('fail', 'error')) as failures,
           r.message
    from meta.pipeline_run r
    left join meta.dbt_result d using (run_id)
    where r.component = %(component)s
    group by r.run_id
    order by r.run_id desc
    limit %(limit)s
"""
MSG_NO_RUN = "No recorded dbt run{which}. Run: python -m tools.dbt_run build"
MSG_RUN = "dbt run {run_id}, {started:%Y-%m-%d %H:%M} ({status})"
MSG_CLEAN = "No warnings or failures."
MSG_RUN_LINE = "{run_id:>6}  {started:%Y-%m-%d %H:%M}  {status:<7} {warnings:>3} warn {failures:>3} fail  {message}"
MESSAGE_CHARS = 120                 # --list cuts each run's summary after this many characters
MSG_USAGE = "Usage: python -m tools.dbt_warnings [run_id | --list]"
# ────────────────────────────────────────────────────────────────────────


def report(conn: psycopg.Connection, run_id: int | None = None) -> str:
    """The explained warnings and failures of run `run_id` (the latest dbt run when None)."""
    with conn.cursor(row_factory=dict_row) as cur:
        run = cur.execute(SELECT_RUN, {"component": COMPONENT, "run_id": run_id}).fetchone()
        if run is None:
            return MSG_NO_RUN.format(which=f" {run_id}" if run_id is not None else "")
        results = cur.execute(SELECT_RESULTS, {"run_id": run["run_id"], "shown": list(SHOWN)}).fetchall()
    header = MSG_RUN.format(run_id=run["run_id"], started=run["started_at"].astimezone(LOCAL_TZ), status=run["status"])
    blocks = [describe(short_name(r["unique_id"]), r["status"], r["failures"], r["explanation"], r["action"],
                       r["sample"], r["message"])
              for r in results]
    summary = run["message"] or ""
    return "\n\n".join([header, *(blocks or [MSG_CLEAN]), summary]).rstrip()


def list_runs(conn: psycopg.Connection, limit: int = LIST_RUNS) -> str:
    with conn.cursor(row_factory=dict_row) as cur:
        runs = cur.execute(SELECT_RUNS, {"component": COMPONENT, "limit": limit}).fetchall()
    if not runs:
        return MSG_NO_RUN.format(which="")
    return "\n".join(MSG_RUN_LINE.format(run_id=r["run_id"], started=r["started_at"].astimezone(LOCAL_TZ),
                                         status=r["status"], warnings=r["warnings"], failures=r["failures"],
                                         message=(r["message"] or "")[:MESSAGE_CHARS])
                     for r in runs)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if len(args) > 1 or (args and args[0] != "--list" and not args[0].isdigit()):
        print(MSG_USAGE, file=sys.stderr)
        return 2
    try:
        with psycopg.connect("", autocommit=True) as conn:   # connection settings from PG* in .env
            print(list_runs(conn) if args == ["--list"] else report(conn, int(args[0]) if args else None))
    except psycopg.OperationalError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
