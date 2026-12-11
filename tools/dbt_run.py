"""Run dbt on the project in dbt/, with the repository's settings, and record the outcome.

dbt connects with the same PG* variables as the loader (.env). Every build, run, seed and test
is recorded: one meta.pipeline_run row (component 'dbt') and one meta.dbt_result row per model,
seed and test. The dbt test pass rate for the evaluation is read from meta.dbt_result.
Other commands (parse, docs, debug, ...) run without recording.

Every test that warns or fails is explained after the build: what it means, what to do, and the
first rows it returned (the test's query run again). The texts come from the test's meta
(explain, fix: dbt/tests/_tests.yml for the singular tests, the model yml for generic ones), else
from EXPLAIN_GENERIC below, filled in with the test's arguments. They are stored with the result
in meta.dbt_result; python -m tools.dbt_warnings prints them again for any run.

Usage (from the repo root, with the venv active):
  python -m tools.dbt_run build                     # seeds, models and tests in dependency order
  python -m tools.dbt_run build --select partner+   # one model and everything after it
  python -m tools.dbt_run test
  python -m tools.dbt_run parse                     # checks the project; needs no database
  python -m tools.dbt_run docs generate             # then: python -m tools.dbt_run docs serve
"""
from __future__ import annotations

import json
import re
import sys
import textwrap
from collections import Counter
from dataclasses import dataclass

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Json

from common.settings import LOCAL_TZ, REPO_ROOT    # importing it loads .env into the environment
from tools.migrate import migrate

# ── Config ──────────────────────────────────────────────────────────────
DBT_DIR = REPO_ROOT / "dbt"
RECORDED_COMMANDS = {"build", "run", "seed", "test", "snapshot"}
COMPONENT = "dbt"
EXPLAINED = {"warn", "fail", "error"}           # test statuses that get an explanation and example rows
SAMPLE_ROWS = 5                                 # example rows kept per explained test
WIDTH = 100                                     # line width of the printed explanations
SAMPLE_CHARS = 200                              # an example row is cut after this many characters
MESSAGE_CHARS = 400                             # an error message is cut after this many characters
INSERT_RUN = "insert into meta.pipeline_run (component, message) values (%s, %s) returning run_id"
INSERT_RESULT = """
    insert into meta.dbt_result (run_id, unique_id, resource_type, status, failures, execution_time, message,
                                 explanation, action, sample)
    values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""
SET_TIMEZONE = "select set_config('TimeZone', %s, true)"      # for this transaction only
FINISH_RUN = "update meta.pipeline_run set finished_at = now(), status = %s, message = %s where run_id = %s"
MSG_NO_DBT = "dbt is not installed in this environment. Run: pip install -r requirements.txt"
MSG_SUMMARY = "dbt {command}: {counts}"
MSG_RECORDED = "recorded as run {run_id} in meta.pipeline_run and meta.dbt_result"
MSG_NO_TEXT = ("No explanation yet: add meta.explain and meta.fix to the test (dbt/tests/_tests.yml for a "
               "singular test).")
MSG_SAMPLE_FAILED = "(the example rows could not be read: {error})"
LABELS = {"warn": "WARN", "fail": "FAIL", "error": "ERROR"}
# Generic tests: (what a hit means, what to do), filled in with the test's arguments ({key},
# {to}, {field}, ...) and {model}, {column}, {alias}. A test's own meta.explain / meta.fix win.
# A new generic test type needs an entry here (tests/test_dbt.py checks it).
EXPLAIN_GENERIC = {
    "unique": (
        "{model}.{column} has the same value in more than one row, but it must be unique.",
        "See the repeated values below: usually a record sent twice, or a duplicate line in a seed.",
    ),
    "not_null": (
        "{model}.{column} is empty in some rows, although the source contract says it is always filled.",
        "Check those records in ACTUAL. If the field can really be empty, mark it nullable in the "
        "contract and drop the test.",
    ),
    "relationships": (
        "{model}.{column} has values that {to}.{field} does not have.",
        "Usually a new code in ACTUAL: add it to {to} (code lists: dbt/seeds), or correct the record.",
    ),
    "scd2_valid": (
        "The history in {model} does not add up: versions overlap or leave gaps, or a key has no "
        "or several current versions.",
        "A bug in the model, not in the data: report it with the rows below.",
    ),
    "consistent_per_key": (
        "In {model}, one {key} has more than one {column}.",
        "Usually a record renamed or recreated in ACTUAL (the same id under a new code, or the "
        "reverse): look the keys below up there.",
    ),
    "unique_combination": (
        "{model} has more than one row with the same {columns}.",
        "A source repeated a record, or a model joined a row twice: see the rows below.",
    ),
    "names_resolved": (
        "Names in {model}.{name_column} matched no code exactly (only by their beginning, or not at all).",
        "Add each name with its code to dbt/seeds/name_alias.csv (with an empty code if ACTUAL no "
        "longer has it), then build again. The full list stays in audit.{alias}.",
    ),
}
# ────────────────────────────────────────────────────────────────────────


@dataclass
class Result:
    unique_id: str
    resource_type: str
    status: str
    failures: int | None
    seconds: float | None
    message: str | None
    explanation: str | None = None
    action: str | None = None
    sample: list[dict] | None = None
    sql: str | None = None                      # the test's compiled query, for the example rows

    @property
    def name(self) -> str:
        return short_name(self.unique_id)

    def record(self, run_id: int) -> tuple:
        sample = Json(self.sample, dumps=_dumps) if self.sample is not None else None
        return (run_id, self.unique_id, self.resource_type, self.status, self.failures, self.seconds,
                self.message, self.explanation, self.action, sample)


def short_name(unique_id: str) -> str:
    """test.bi_platform.unique_product_product_key.1a2b3c → unique_product_product_key"""
    parts = unique_id.split(".")
    return parts[2] if len(parts) >= 3 else unique_id


def _dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def dbt_args(args: list[str]) -> list[str]:
    """The arguments with this repository's project and profile folder added."""
    return [*args, "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR)]


def is_recorded(args: list[str]) -> bool:
    return bool(args) and args[0] in RECORDED_COMMANDS


class _Arguments(dict):
    """A test's arguments for str.format_map: an argument the test does not have reads as ?."""
    def __missing__(self, key: str) -> str:
        return "?"


def _argument(value) -> str:
    """ref('payment_method') → payment_method; a list → a, b; anything else as written."""
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    m = re.search(r"ref\(\s*['\"]([^'\"]+)['\"]", str(value))
    return m.group(1) if m else str(value)


def _flat(text) -> str:
    return " ".join(str(text or "").split())


def explain(node) -> tuple[str, str]:
    """(what a hit means, what to do) for a test node: its own meta.explain / meta.fix, else the
    EXPLAIN_GENERIC text of its test type filled in with its arguments, else its description."""
    meta = {**(getattr(node, "meta", None) or {}), **(getattr(getattr(node, "config", None), "meta", None) or {})}
    if meta.get("explain"):
        return _flat(meta["explain"]), _flat(meta.get("fix"))
    metadata = getattr(node, "test_metadata", None)
    texts = EXPLAIN_GENERIC.get(getattr(metadata, "name", None))
    if texts:
        args = _Arguments({k: _argument(v) for k, v in (metadata.kwargs or {}).items()})
        attached = getattr(node, "attached_node", None)
        args["model"] = attached.split(".")[-1] if attached else args["model"]
        args["column"] = args.get("column_name") or getattr(node, "column_name", None) or "?"
        args["alias"] = getattr(node, "alias", None) or "?"
        return texts[0].format_map(args), texts[1].format_map(args)
    return (_flat(getattr(node, "description", None)) or MSG_NO_TEXT), ""


def node_results(result) -> list[Result]:
    """One Result for every node dbt ran; tests that warned or failed come with their explanation."""
    rows = []
    for r in getattr(result, "results", None) or []:
        node = r.node
        row = Result(
            unique_id=node.unique_id,
            resource_type=str(getattr(node.resource_type, "value", node.resource_type)),
            status=str(getattr(r.status, "value", r.status)),
            failures=r.failures,
            seconds=round(r.execution_time, 3) if r.execution_time is not None else None,
            message=r.message,
        )
        if row.resource_type == "test" and row.status in EXPLAINED:
            row.explanation, row.action = explain(node)
            row.sql = getattr(node, "compiled_code", None)
        rows.append(row)
    return rows


def add_samples(conn: psycopg.Connection, rows: list[Result]) -> None:
    """The first SAMPLE_ROWS rows of every explained test, by running its query again."""
    for row in rows:
        if not row.sql or row.status == "error":            # an error test's query does not run
            continue
        query = f"select * from (\n{row.sql.strip().rstrip(';')}\n) as failures limit {SAMPLE_ROWS}"
        try:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                cur.execute(SET_TIMEZONE, (str(LOCAL_TZ),))          # times as the business reads them
                row.sample = [dict(r) for r in cur.execute(query).fetchall()]
        except psycopg.Error as exc:
            row.sample = [{"note": MSG_SAMPLE_FAILED.format(error=str(exc).splitlines()[0])}]


def describe(name: str, status: str, failures: int | None, explanation: str | None, action: str | None,
             sample: list[dict] | None, message: str | None = None) -> str:
    """One explained test (or failed model), ready to print."""
    count = f" — {failures} row{'s' if failures != 1 else ''}" if failures else ""
    lines = [f"{LABELS.get(status, status.upper())}  {name}{count}"]
    wrap = textwrap.TextWrapper(width=WIDTH, initial_indent="  ", subsequent_indent="  ")
    if explanation:
        lines += wrap.wrap(explanation)
    if action:
        lines += textwrap.TextWrapper(width=WIDTH, initial_indent="  Do: ", subsequent_indent="      ").wrap(action)
    if status == "error" and message:
        lines += wrap.wrap(_flat(message)[:MESSAGE_CHARS])
    for row in sample or []:
        text = "  ".join(f"{k}={_value(v)}" for k, v in row.items())
        lines.append(f"    · {text[:SAMPLE_CHARS]}")
    return "\n".join(lines)


def _value(v) -> str:
    return "∅" if v is None else str(v)


def summary(command: str, rows: list[Result], success: bool, error: BaseException | None) -> str:
    counts = Counter(f"{r.resource_type} {r.status}" for r in rows)
    text = ", ".join(f"{n} {what}" for what, n in sorted(counts.items())) or ("ok" if success else "failed")
    if error is not None:
        text += f"; {type(error).__name__}: {error}"
    return MSG_SUMMARY.format(command=command, counts=text)


def run(args: list[str], conn: psycopg.Connection | None = None, echo: bool = True) -> tuple[bool, int | None]:
    """Run dbt with `args`. Records the run in meta when the command is recorded and conn is given.

    Returns (success, run_id). run_id is None when nothing was recorded.
    """
    try:
        from dbt.cli.main import dbtRunner
    except ImportError:
        raise SystemExit(MSG_NO_DBT) from None

    run_id = None
    if conn is not None and is_recorded(args):
        migrate(conn, echo=echo)
        run_id = conn.execute(INSERT_RUN, (COMPONENT, " ".join(args))).fetchone()[0]

    outcome = dbtRunner().invoke(dbt_args(args))
    rows = node_results(outcome.result)
    text = summary(" ".join(args), rows, outcome.success, outcome.exception)
    if run_id is not None:
        add_samples(conn, rows)
    if echo:
        explained = [r for r in rows if r.explanation is not None]
        if explained:
            print()
            print("\n\n".join(describe(r.name, r.status, r.failures, r.explanation, r.action, r.sample, r.message)
                              for r in explained))
            print()
        print(text)

    if run_id is not None:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.executemany(INSERT_RESULT, [r.record(run_id) for r in rows])
            conn.execute(FINISH_RUN, ("ok" if outcome.success else "failed", text, run_id))
        if echo:
            print(MSG_RECORDED.format(run_id=run_id))
    return outcome.success, run_id


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if not is_recorded(args):
        success, _ = run(args)
        return 0 if success else 1
    try:
        with psycopg.connect("", autocommit=True) as conn:   # connection settings from PG* in .env
            success, _ = run(args, conn)
    except psycopg.OperationalError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
