"""dbt project: it always parses; against Postgres (when configured) it builds history correctly.

The database test uses the test_db fixture (tests/conftest.py): an EMPTY test database in
BI_TEST_DSN, never the development one.

Scenario, built from the invented fixture (partners 01001, 02002, 00003):
  1. full file       all three partners; 00003 gets extra group 1, a code the main groups also use
  2. scheduled file  01001: main group 1 → 2, shipping address 7002 removed, own_contact_name and
                     open_invoice_amount changed; 02002 repeated, only its group renamed in ACTUAL
                     (4 "Export" → "Export partnerek": a rename is not a new version)
  3. backfill file   names instead of codes, as the converter writes them: 09999 (names in other
                     case, accents and dash), 09998 (an old payment method name, matched by its
                     alias), 09997 (a payment method name ACTUAL never had, matched by its beginning:
                     the build's only warning), 09996 (the group's name before the rename, still
                     matched), 09995 (a retired group); and 00003 again with a different name (ignored)
The names are matched against the test's own code lists (NAME_SEEDS): its payment methods and price
columns, an invented old name and an invented retired group, never the seed files you maintain.
"""
from __future__ import annotations

import copy
import json
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from common.contract import load_contract
from common.settings import LOCAL_TZ, data_paths
from tests.conftest import (FIXTURE, PAYMENT_METHOD_COLUMNS, TEST_SETTINGS, check_role_access, run_dbt,
                            seed_rows)

SOURCE = "partner_export"
T_FULL = datetime(2026, 10, 13, 8, 0, tzinfo=LOCAL_TZ)
T_DELTA = datetime(2026, 10, 14, 8, 0, tzinfo=LOCAL_TZ)
T_BACKFILL = datetime(2026, 10, 14, 12, 0, tzinfo=LOCAL_TZ)
VALID_FROM_MIN = datetime.fromisoformat(TEST_SETTINGS["valid_from_min"])
VALID_TO_MAX = datetime.fromisoformat(TEST_SETTINGS["valid_to_max"])
AS_OF = {"as_of": "2026-10-15 08:00:00+02"}     # freshness measured the day after the last file
OLD_NAME = "Utánvét régi neve (teszt)"           # invented: an old name of payment method 3
RETIRED_GROUP = "Megszűnt csoport (teszt)"       # invented: a partner group ACTUAL no longer has
NEVER_REAL = "Bankkártya POS - Nem létező (teszt)"    # no payment method has it: matched by its beginning only
NAME_SEEDS = {   # the code lists the backfill names are matched against (core.code_name)
    "payment_method": seed_rows(
        PAYMENT_METHOD_COLUMNS,
        (1, "Készpénz", "cash", "Készpénz", False, False),                     # the partner fixture's
        (2, "Átutalás", "transfer", "Átutalás", True, False),
        (3, "Utánvét - GLS", "cash_on_delivery", "Utánvét", False, False),
        (5, "Bankkártya", "card", "Bankkártya", False, False),
        (6, "Bankkártya POS", "card_pos", "Bankkártya POS", False, False),
        (8, "Bankkártya - Fizetve", "card", "Bankkártya", False, True)),        # a variant of 5: marked paid
    "price_column": seed_rows("price_id price_column_name currency", (1, "Listaár", "HUF"),
                              (8, "EUR exportár", "EUR")),
    "name_alias": seed_rows("code_list name code", ("payment_method", OLD_NAME, "3"),
                            ("partner_group", RETIRED_GROUP, None)),
}
BACKFILL_PARTNERS = [   # code, group, price column, payment method: names as in an Excel export
    ("09999", "végfelhasználó", "Listaár", "BANKKÁRTYA – fizetve"),
    ("09998", "Viszonteladó", "listaar", OLD_NAME),
    ("09997", "Gépépítő", "EUR exportár", NEVER_REAL),
    ("09996", "Export", "EUR exportár", "Átutalás"),
    ("09995", RETIRED_GROUP, "Listaár", "Átutalás"),
]


def test_dbt_project_parses():
    pytest.importorskip("dbt.cli.main")
    from tools.dbt_run import DBT_DIR, EXPLAIN_GENERIC, run

    success, run_id = run(["parse"], echo=False)
    assert success and run_id is None

    # every test can explain itself: a singular test by its entry in dbt/tests/_tests.yml, a generic
    # one by its own meta or by the text of its type in tools/dbt_run.py
    manifest = json.loads((DBT_DIR / "target" / "manifest.json").read_text(encoding="utf-8"))
    tests = [n for n in manifest["nodes"].values() if n["resource_type"] == "test"]
    singular = {n["name"] for n in tests if not n.get("test_metadata")}
    assert singular == {p.stem for p in (DBT_DIR / "tests").glob("*.sql")}
    unexplained = sorted(n["name"] for n in tests if not n.get("test_metadata")
                         and not (n["config"]["meta"].get("explain") and n["config"]["meta"].get("fix")))
    assert unexplained == [], "add them to dbt/tests/_tests.yml"
    untyped = sorted({n["test_metadata"]["name"] for n in tests if n.get("test_metadata")
                      and not n["config"]["meta"].get("explain")} - set(EXPLAIN_GENERIC))
    assert untyped == [], "add their texts to EXPLAIN_GENERIC in tools/dbt_run.py"


def test_tests_pin_every_setting():
    """The database tests build with TEST_SETTINGS (tests/conftest.py), never with the values in
    dbt/dbt_project.yml, so tuning one there never breaks a test: a new var must be pinned too."""
    from tools.dbt_run import DBT_DIR

    project = yaml.safe_load((DBT_DIR / "dbt_project.yml").read_text(encoding="utf-8"))
    unpinned_or_gone = sorted(set(project["vars"]) ^ set(TEST_SETTINGS))
    assert unpinned_or_gone == [], "TEST_SETTINGS in tests/conftest.py must list exactly the vars of dbt_project.yml"


def test_generic_explanations_name_the_test_arguments():
    from tools.dbt_run import describe, explain

    node = SimpleNamespace(
        config=SimpleNamespace(meta={}), meta={}, alias="relationships_partner_x",
        attached_node="model.bi_platform.partner", column_name="payment_method_id",
        test_metadata=SimpleNamespace(name="relationships", kwargs={
            "column_name": "payment_method_id", "to": "ref('payment_method')", "field": "payment_method_id",
            "model": "{{ get_where_subquery(ref('partner')) }}"}))
    what, do = explain(node)
    assert what == "partner.payment_method_id has values that payment_method.payment_method_id does not have."
    assert "payment_method" in do and "{" not in do
    # a test's own meta wins; an argument a text names but the test lacks reads as ?
    node.config.meta = {"explain": "Own\n  text.", "fix": "Own fix."}
    assert explain(node) == ("Own text.", "Own fix.")
    node.config.meta, node.test_metadata = {}, SimpleNamespace(name="consistent_per_key", kwargs={})
    assert "?" in explain(node)[0]

    block = describe("t", "warn", 2, "What.", "Do this.", [{"a": 1, "b": None}, {"a": 2, "b": "x"}])
    assert block.splitlines() == ["WARN  t — 2 rows", "  What.", "  Do: Do this.", "    · a=1  b=∅", "    · a=2  b=x"]


# ── scenario files ──

def _partners(root: ET.Element) -> dict[str, ET.Element]:
    return {p.findtext("partner_id"): p for p in root.findall("partner")}


def _set(partner: ET.Element, tag: str, value: str) -> None:
    el = partner.find(tag)
    if el is None:
        el = ET.SubElement(partner, tag)
    el.text = value


def _write(root: ET.Element, inbox: Path, exported_at: datetime, kind: str) -> None:
    inbox.mkdir(parents=True, exist_ok=True)
    name = load_contract(SOURCE).build_file_name(exported_at, kind)
    ET.ElementTree(root).write(inbox / name, encoding="UTF-8", xml_declaration=True)


def write_scenario(inbox: Path) -> None:
    full = ET.parse(FIXTURE).getroot()
    for p in full.findall("partner"):
        _set(p, "own_contact_name", "Teszt Elek")
    extra = ET.SubElement(_partners(full)["00003"].find("partnergroups"), "partnergroup")
    _set(extra, "partnergroup_id", "1")
    _set(extra, "partnergroup_name", "Akciós lista")
    _write(full, inbox, T_FULL, "full")

    delta = copy.deepcopy(full)
    partners = _partners(delta)
    delta.remove(partners["00003"])
    alfa = partners["01001"]
    _set(alfa, "partnergroup_id", "2")
    _set(alfa, "partnergroup_name", "Gépépítő")
    _set(alfa, "own_contact_name", "Minta Márta")
    _set(alfa, "open_invoice_amount", "1000.0000")
    _set(partners["02002"], "partnergroup_name", "Export partnerek")      # group 4 renamed in ACTUAL
    addresses = alfa.find("partneraddresses")
    for a in addresses.findall("partneraddress"):
        if a.findtext("address_id") == "7002":
            addresses.remove(a)
    _write(delta, inbox, T_DELTA, "scheduled")

    backfill = ET.Element("partners")
    known = copy.deepcopy(_partners(full)["00003"])
    _set(known, "name", "Backfill Name Must Be Ignored")
    backfill.append(known)
    for code, group, price, payment in BACKFILL_PARTNERS:
        new = ET.SubElement(backfill, "partner")
        for tag, value in [("partnerid", code.lstrip("0")), ("partner_id", code), ("name", f"Próba {code} Bt."),
                           ("partnergroup_name", group), ("price_name", price), ("currency", "HUF"),
                           ("payment_method_name", payment), ("city", "Budapest, XI. kerület")]:
            _set(new, tag, value)
        address = ET.SubElement(ET.SubElement(new, "partneraddresses"), "partneraddress")
        for tag, value in [("address_type", "1"), ("default_address", "1"), ("city", "Budapest"),
                           ("district", "11"), ("country", "Magyarország")]:
            _set(address, tag, value)
    _write(backfill, inbox, T_BACKFILL, "backfill")


# ── build against Postgres (needs BI_TEST_DSN) ──

def test_build_keeps_history(data_dir, test_db):
    pytest.importorskip("dbt.cli.main")
    from loader.load import run as load

    conn = test_db
    paths = data_paths()
    write_scenario(paths.inbox)
    assert load(SOURCE, conn, paths, echo=False).loaded == 3

    success, run_id = run_dbt(conn, "build", seeds=NAME_SEEDS, settings=AS_OF)
    assert success
    assert conn.execute("select status from meta.pipeline_run where run_id = %s", (run_id,)).fetchone() == ("ok",)
    not_ok = conn.execute("select unique_id, status from meta.dbt_result where run_id = %s "
                          "and status not in ('success', 'pass')", (run_id,)).fetchall()
    assert [status for _, status in not_ok] == ["warn"] and "payment_method_matched_by" in not_ok[0][0]
    # the warning is stored explained, with the rows it found; passing tests are not
    assert conn.execute("select count(*) from meta.dbt_result where run_id = %s and status = 'pass' "
                        "and coalesce(explanation, action, sample::text) is not null", (run_id,)).fetchone() == (0,)
    explanation, action, sample = conn.execute(
        "select explanation, action, sample from meta.dbt_result where run_id = %s and unique_id = %s",
        (run_id, not_ok[0][0])).fetchone()
    assert explanation.startswith("Names in partner_observation.payment_method_name matched no code exactly")
    assert "name_alias.csv" in action and "audit.unmatched_payment_method_names" in action
    assert sample == [{"name": NEVER_REAL, "matched_by": "prefix", "occurrences": 1}]
    from tools.dbt_warnings import report
    printed = report(conn, run_id)
    assert f"dbt run {run_id}" in printed and "WARN  names_resolved_partner_observation_payment_method" in printed
    assert f"name={NEVER_REAL}  matched_by=prefix  occurrences=1" in printed

    def q(sql: str, *params):
        return conn.execute(sql, params).fetchall()

    # 01001: the group change starts version 2; the first version is backdated
    assert q("select version_no, group_id, is_current, valid_from, valid_to from core.partner "
             "where partner_code = '01001' order by version_no") == [
        (1, "1", False, VALID_FROM_MIN, T_DELTA),
        (2, "2", True, T_DELTA, VALID_TO_MAX),
    ]
    # not versioned: latest value on every version
    assert q("select distinct own_contact_name, open_invoice_amount from core.partner "
             "where partner_code = '01001'") == [("Minta Márta", 1000)]
    # repeated unchanged → still one version; backfill never overrides a real export
    assert q("select partner_code, count(*), max(name), max(source_file_kind) from core.partner "
             "where partner_code in ('02002', '00003') group by 1 order by 1") == [
        ("00003", 1, "Kecskés Tihamér Ödön", "full"),
        ("02002", 1, "Beta Versuchs GmbH", "full"),
    ]
    # a backfill-only partner: present, not in the full file, district parsed
    assert q("select source_file_kind, in_latest_full_export, city, district, country "
             "from core.partner where partner_code = '09999'") == [
        ("backfill", False, "Budapest", "XI", "Magyarország")]
    # backfill names → codes: exact after normalising, by alias, by beginning (the one warning), by a
    # group's name before its rename, and a retired group (no code, no warning)
    assert q("select partner_code, group_id, price_id, payment_method_id, group_matched_by, price_matched_by, "
             "payment_method_matched_by from core.partner_observation where file_kind = 'backfill' "
             "order by partner_code") == [
        ("09995", None, 1, 2, "retired", "exact", "exact"),
        ("09996", "4", 8, 2, "exact", "exact", "exact"),
        ("09997", "2", 8, 6, "exact", "exact", "prefix"),
        ("09998", "1", 1, 3, "exact", "exact", "exact"),
        ("09999", "3", 1, 8, "exact", "exact", "exact"),
    ]
    assert q("select name, matched_by, occurrences from audit.unmatched_payment_method_names") == [
        (NEVER_REAL, "prefix", 1)]
    assert q("select count(*) from core.partner where in_latest_full_export and is_current") == [(3,)]
    # Budapest without a district in the city: the district comes from the postal code (1095)
    assert q("select city, district from core.partner where partner_code = '00003'") == [("Budapest", "IX")]
    # the removed address ends when it disappeared; the others stay current
    assert q("""select address_ref, is_current, valid_to = %s from core.partner_address
                where partner_code = '01001' order by address_ref""", T_DELTA) == [
        ("7001", True, False), ("7002", False, True)]
    assert q("select address_ref, district from core.partner_address where partner_code = '09999'") == [
        ("type-1", "XI")]
    # main and extra groups are separate code lists: code 1 means a different group in each
    assert q("select group_id, group_name from core.partner_group where group_id in ('1', '2', '4') "
             "order by 1") == [("1", "Viszonteladó"), ("2", "Gépépítő"), ("4", "Export partnerek")]
    assert q("select extra_group_id, extra_group_name from core.partner_extra_group order by 1") == [
        ("1", "Akciós lista"), ("9", "Kiemelt")]
    assert q("select partner_code, extra_group_id from core.partner_extra_group_membership "
             "order by 1") == [("00003", "1"), ("02002", "9")]
    assert q("select count(*) from core.partner_contact where partner_code = '01001'") == [(2,)]
    # a finance contact by its position ("pénzügy"); an empty or other position is not one
    assert q("select partner_code, position, is_finance_contact from core.partner_contact "
             "order by 1, 2 nulls last") == [
        ("01001", "pénzügy", True), ("01001", None, False), ("02002", "Einkauf", False)]
    # the mart: one row per version, codes resolved
    assert q("select count(*), count(*) filter (where is_current) from mart.dim_customer") == [(9, 8)]
    # region and NUTS 2 from the county, as the seed maps it; a foreign partner's own county (Wien)
    # gets no region and no warning; no county (backfill) → none
    region = {county: tuple(rest) for county, *rest in q(
        "select county, region, nuts2_code, nuts2_name from core.hu_county_region")}
    assert q("select distinct partner_code, county, region, nuts2_code, nuts2_name from mart.dim_customer "
             "where partner_code in ('00003', '01001', '02002') order by 1") == [
        ("00003", "Budapest", *region["Budapest"]),
        ("01001", "Bács-Kiskun", *region["Bács-Kiskun"]),
        ("02002", "Wien", None, None, None)]
    # a renamed group shows its latest name, also on a partner that came with the old one
    assert q("select partner_code, group_name from mart.dim_customer where group_id = '4' order by 1") == [
        ("02002", "Export partnerek"), ("09996", "Export partnerek")]
    assert q("select group_name, price_column_name, payment_method_name, pays_later from mart.dim_customer "
             "where partner_code = '01001' and is_current") == [("Gépépítő", "Listaár", "Átutalás", True)]
    # a "- Fizetve" variant is its own method but the same payment type as the legacy one
    assert q("select payment_method_name, payment_type, payment_type_name, pays_later from mart.dim_customer "
             "where partner_code = '09999'") == [("Bankkártya - Fizetve", "card", "Bankkártya", False)]
    # every reader reads its schemas and nothing else (Metabase the mart, the lookup API its own)
    check_role_access(conn)
