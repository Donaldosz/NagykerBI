"""Shared test setup. Tests never read .env secrets: they use a fixed test key."""
from __future__ import annotations

import json
import os
import sys
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import common.settings  # noqa: E402,F401  (loads .env, which may hold BI_TEST_DSN)
from anonymiser.pseudonyms import Pseudonymiser  # noqa: E402

TEST_KEY = bytes.fromhex("5e" * 32)
OTHER_KEY = bytes.fromhex("a7" * 32)
FACTOR_MIN, FACTOR_MAX = Decimal("0.85"), Decimal("0.97")
LIST_RANGE = (Decimal("1.05"), Decimal("1.30"))       # an item's list-price factor
COST_RANGE = (Decimal("0.40"), Decimal("0.55"))       # an item's purchase-price factor, below FACTOR_MIN
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "partner_export_sample.xml"

# ── Test database ──
PIPELINE_SCHEMAS = ["app", "audit", "lookup_margin", "lookup", "mart_margin", "mart", "core", "staging", "raw",
                    "meta"]   # everything the pipeline and the API create
CONNECT_TIMEOUT = 10                # seconds: a wrong host fails fast instead of after psycopg's 130 s
LOCK_TIMEOUT = "10s"                # a session holding a lock fails the test instead of hanging it
PG_VARIABLES = {"host": "PGHOST", "port": "PGPORT", "user": "PGUSER", "password": "PGPASSWORD",
                "dbname": "PGDATABASE"}
MSG_DEV_DATABASE = "BI_TEST_DSN must name a separate test database, not the development one ({db})."
MSG_LOCKED = ("Another session holds a lock in the test database ({db}); close it (psql, a database "
              "tool, a stopped test run), then run the tests again.")


# Each login role reads every table of its schemas and no other table (sql/013, 020, 026)
ROLE_SCHEMAS = {
    "metabase_reader": {"mart"},
    "metabase_margin": {"mart", "mart_margin"},
    "lookup_api": {"lookup"},
    "lookup_api_margin": {"lookup", "lookup_margin"},
    "lookup_app": {"app"},
}


def check_role_access(conn) -> None:
    """Every login role reads exactly the tables of its schemas in ROLE_SCHEMAS, whatever dbt built:
    a new table can be neither missed by its readers nor visible to anyone else."""
    tables = {r[0] for r in conn.execute(
        """select table_schema || '.' || table_name from information_schema.tables
           where table_schema not in ('pg_catalog', 'information_schema')""").fetchall()}
    for role, schemas in ROLE_SCHEMAS.items():
        expected = {t for t in tables if t.split(".")[0] in schemas}
        assert expected, f"{role}: no table in {schemas}"
        assert set(readable_tables(conn, role)) == expected, role


def readable_tables(conn, role: str) -> list[str]:
    """schema.table of every table `role` may read: usage on the schema and select on the table."""
    return [r[0] for r in conn.execute(
        """select table_schema || '.' || table_name from information_schema.tables
           where table_schema not in ('pg_catalog', 'information_schema')
             and has_schema_privilege(%s, table_schema, 'usage')
             and has_table_privilege(%s, format('%%I.%%I', table_schema, table_name), 'select')
           order by 1""", (role, role)).fetchall()]


def make_pseudo() -> Pseudonymiser:
    return Pseudonymiser(TEST_KEY, FACTOR_MIN, FACTOR_MAX, list_range=LIST_RANGE, cost_range=COST_RANGE)


@pytest.fixture
def pseudo() -> Pseudonymiser:
    return make_pseudo()


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "data"


def copy_fixture(folder: Path) -> Path:
    """The fixture copied to a plain ACTUAL-style name, as the real export would be."""
    target = folder / "export" / "partner_export.xml"
    target.parent.mkdir(parents=True)
    target.write_bytes(FIXTURE.read_bytes())
    os.utime(target, (1791297000, 1791297000))     # fixed mtime → fixed {ts}
    return target


@pytest.fixture
def real_file(tmp_path: Path) -> Path:
    return copy_fixture(tmp_path)


@pytest.fixture
def test_db(monkeypatch: pytest.MonkeyPatch):
    """An autocommit connection to the EMPTY test database (see empty_test_db)."""
    with empty_test_db(monkeypatch) as conn:
        yield conn


@contextmanager
def empty_test_db(monkeypatch: pytest.MonkeyPatch):
    """An autocommit connection to the EMPTY test database in BI_TEST_DSN, with every pipeline
    schema dropped first. Skips without BI_TEST_DSN and refuses the development database.
    A context manager, so that a module-scoped fixture can share one build (tests/test_api.py).

    The PG* variables point at the test database for the test's duration, so everything that
    connects through them (dbt, the command-line tools) reaches it too. Like libpq, what the DSN
    does not state (e.g. the password) comes from the environment, which holds .env.
    """
    dsn = os.environ.get("BI_TEST_DSN")
    if not dsn:
        pytest.skip("BI_TEST_DSN not set")
    import psycopg
    from psycopg.conninfo import conninfo_to_dict

    params = conninfo_to_dict(dsn)
    if params.get("dbname") in (None, os.environ.get("PGDATABASE", "bi")):
        pytest.fail(MSG_DEV_DATABASE.format(db=os.environ.get("PGDATABASE", "bi")))
    for key, var in PG_VARIABLES.items():
        if params.get(key):
            monkeypatch.setenv(var, str(params[key]))

    with psycopg.connect(dsn, autocommit=True, connect_timeout=CONNECT_TIMEOUT,
                         options=f"-c lock_timeout={LOCK_TIMEOUT}") as conn:
        try:
            conn.execute(f"drop schema if exists {', '.join(PIPELINE_SCHEMAS)} cascade")
        except psycopg.errors.LockNotAvailable:
            pytest.fail(MSG_LOCKED.format(db=params.get("dbname")))
        yield conn


# ── dbt in database tests (run_dbt) ──
# A test builds with its own inputs, never with what dbt/dbt_project.yml and the seeds you maintain
# happen to hold, so tuning a setting or editing a seed never breaks a test.
#   TEST_SETTINGS  every var of dbt_project.yml with the value the tests were written for (test_dbt.py
#                  checks that none is missing); a test changes one with settings=…
#   SAMPLE_SEEDS   the rows the invented samples rely on (the partner fixture, tests/*_samples.py):
#                  each of these seeds holds exactly these rows instead of its file's; a test states
#                  other rows with seeds=…
# The other seeds load from their files: codes the logic itself is built on (invoice prefixes,
# special items, item group line types, currencies, payment timings, the codes and days of the aging
# bands, the payment ratings), whose change is a rule change made with its tests, and code lists
# whose labels a test compares with the seed's table, never with a literal (regions, labels).
TEST_SETTINGS = {
    "valid_from_min": "1900-01-01 00:00:00+00",
    "valid_to_max": "9999-12-31 00:00:00+00",
    "full_file_min_ratio": 0.9,
    "full_file_volume_exempt": ["szabad_szr_export", "visszaigazolas"],
    "range_file_min_ratio": 0.3333,
    "range_file_min_days": 3,
    "range_file_history": 10,
    "range_file_min_history": 3,
    "price_jump_max_ratio": 0.5,
    "recent_invoice_days": 30,
    "payment_date_unknown_after_days": 365,
    "payment_balance_tolerance": 1,
    "home_country": "Magyarország",
    "target_history_years": 3,
    "stock_sold_check_days": 365,
    "payment_score_window_days": 365,
    "payment_grace_days": 3,
    "payment_score_min_invoices": 3,
    "payment_score_good_share": 0.9,
    "payment_score_poor_share": 0.5,
    "settle_after_days": 90,
    "status_window_months": 12,
    "occasional_max_invoices": 2,
    "usual_gap_months": 24,
    "usual_gap_min_purchase_days": 4,
    "overdue_gap_factor": 3,
    "overdue_min_days": 30,
    "growth_stable_band": 0.1,
    "lookup_window_months": 12,
    "lookup_top_items": 20,
    "lapsed_quiet_days": 90,
    "lapsed_min_invoices": 3,
    "lapsed_items": 5,
}
SEED_SCHEMA = "core"                # +schema of the seeds in dbt/dbt_project.yml
PAYMENT_METHOD_COLUMNS = \
    "payment_method_id payment_method_name payment_type payment_type_name pays_later marked_paid"
SAMPLE_FRESHNESS_DAYS = 3           # the age every source may have in the samples (files of Oct–Nov 2026)
MSG_OWN_VARS = "Pass dbt vars as settings=…, not --vars: run_dbt gives every command TEST_SETTINGS."
MSG_SEEDS_BUILD_ONLY = "seeds=… needs a build: only a build loads the seeds."
MSG_SEED_FAILED = "dbt seed failed (see its output above)"


def seed_rows(columns: str, *rows: tuple) -> list[dict]:
    """A seed's rows as run_dbt takes them, written like the CSV:
    seed_rows("year target_huf", (2026, 1000)) → [{"year": 2026, "target_huf": 1000}]."""
    names = columns.split()
    return [dict(zip(names, row, strict=True)) for row in rows]


SAMPLE_SEEDS = {
    # the payment methods of the partner fixture (ids 1, 2) and those the sample invoices and
    # payments name (átutalás, bankkártya, Előre utalás - Kiegyenlítve); no old names
    "payment_method": seed_rows(
        PAYMENT_METHOD_COLUMNS,
        (1, "Készpénz", "cash", "Készpénz", False, False),
        (2, "Átutalás", "transfer", "Átutalás", True, False),
        (5, "Bankkártya", "card", "Bankkártya", False, False),
        (10, "Előre utalás - Kiegyenlítve", "transfer_in_advance", "Előre utalás", False, True)),
    "name_alias": [],
    # the price columns of the partner fixture and the item samples
    "price_column": seed_rows("price_id price_column_name currency", (1, "Listaár", "HUF"),
                              (8, "EUR exportár", "EUR")),
    # the finance contact of the partner fixture (position "pénzügy")
    "contact_role_keyword": seed_rows("role keyword", ("finance", "penzugy")),
    # a target for the year of the sample invoices, none for any other year
    "revenue_target": seed_rows("year target_huf", (2026, 1_000_000_000)),
    # the samples' invoice numbers are invented: no real explained gap applies to them
    "invoice_number_gap_known": [],
    "source_freshness": seed_rows("source_id max_age_days", *(
        (contract.stem, SAMPLE_FRESHNESS_DAYS) for contract in sorted((REPO_ROOT / "sources").glob("[!_]*.yml")))),
}


def run_dbt(conn, *args: str, seeds: dict[str, list[dict]] | None = None,
            settings: dict | None = None) -> tuple[bool, int | None]:
    """Run dbt on the test database like python -m tools.dbt_run <args> (recorded in meta), with the
    test's own inputs instead of the ones you maintain:
      settings  dbt vars on top of TEST_SETTINGS, which every command gets
      seeds     seed name → rows (seed_rows), on top of SAMPLE_SEEDS; a build only. The build loads
                every seed file, gives each seed of SAMPLE_SEEDS and `seeds` exactly its rows there,
                then builds the rest (seed tests included) on them. To add to a sample seed, list
                both: {"payment_method": [*SAMPLE_SEEDS["payment_method"], *more]}
    A later run or test in the same test keeps those rows: only a build reloads the seeds.
    Returns (success, run_id) of the command asked for."""
    from tools.dbt_run import run

    assert "--vars" not in args, MSG_OWN_VARS
    assert seeds is None or args[0] == "build", MSG_SEEDS_BUILD_ONLY
    variables = ["--vars", json.dumps({**TEST_SETTINGS, **(settings or {})}, ensure_ascii=False)]
    if args[0] == "build":
        success, _ = run(["seed", *variables], conn, echo=False)
        assert success, MSG_SEED_FAILED
        for seed, rows in {**SAMPLE_SEEDS, **(seeds or {})}.items():
            set_seed_rows(conn, seed, rows)
        args = (*args, "--exclude-resource-type", "seed")
    return run([*args, *variables], conn, echo=False)


def set_seed_rows(conn, seed: str, rows: list[dict]) -> None:
    """The loaded seed's table holds exactly `rows` (column → value; a column a row leaves out is
    empty). run_dbt calls it; a test may too, between a build and a dbt test of that seed."""
    from psycopg import sql

    table = sql.Identifier(SEED_SCHEMA, seed)
    with conn.transaction():
        conn.execute(sql.SQL("delete from {}").format(table))
        for row in rows:
            columns = sql.SQL(", ").join(map(sql.Identifier, row))
            values = sql.SQL(", ").join([sql.Placeholder()] * len(row))
            conn.execute(sql.SQL("insert into {} ({}) values ({})").format(table, columns, values), list(row.values()))
