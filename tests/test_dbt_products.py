"""dbt on items (slice 3), against Postgres: needs BI_TEST_DSN (see test_db in tests/conftest.py).

Scenario: the invented item, group, partner and invoice exports, anonymised as in the university
phase, so item codes and names are pseudonymised and every join must still hold. 00.349.0 is in
no item file: invoices name it, so it becomes a placeholder. VSR 3/8, an item of this test only, is
sold on VSz-2026/00101 (13 Oct) and renamed VSR 3/8-N in ACTUAL on the 15th (same internal id).
Three item files:
  P1  full       2026-10-01  every other item
  P2  scheduled  2026-10-08  00.258.0's HUF list price 3990 → 4500             loaded LAST (late)
  P3  full       2026-10-15  00.258.0 back to 3990; 431 MLL moves group 0111 → 0112; VSR 1/4's HUF
                             list price 1234 → 2000 (+62 %); PU-8x6-K's sale price is over and it
                             moves to group 024, which the group file does not have; VSR 3/8 is
                             VSR 3/8-N
P2 arrives after P3, so 00.258.0's history A → B → A comes out right only if the order is decided
at build time. The deprecated shipping item points to GLS_szallitas as its substitute. Expected
warnings: the partner file is older than its limit (FRESHNESS), partner 05555 and item 00.349.0 are
unknown, a group is unknown, a list price jumped (more than the 50 % of TEST_SETTINGS).
"""
from __future__ import annotations

import copy
from datetime import datetime
from decimal import Decimal

import pytest

import tests.invoice_samples as samples
from anonymiser.anonymise import anonymise_file
from common.settings import LOCAL_TZ, data_paths
from tests.conftest import run_dbt, seed_rows
from tests.invoice_samples import write_invoice_exports
from tests.product_samples import PRODUCTS, _price, write_category_export, write_product_export

T1, T2, T3 = (datetime(2026, 10, day, 6, 0, tzinfo=LOCAL_TZ) for day in (1, 8, 15))
AS_OF = {"as_of": "2026-10-18 05:00:00+02"}       # the newest item file is under 3 days old; the partner file is not
FRESHNESS = seed_rows("source_id max_age_days",   # the limits the freshness scenarios are written for, in days
                      ("partner_export", 3), ("vegszamlak", 3), ("cikk_export", 3))
MISSING = "00.349.0"
RENAMED = {"primary_id": "3713", "product_id": "VSR 3/8", "category_id": "0112", "name_hu": 'Gyorsleürítő, 3/8"',
           "supplier": "K&K Pneumatik S.R.L.", "supplier_product_id": "KK-QE-038", "ctn": "84812090",
           "weight": "0.0710", "weighted_average_price": "905.0000",
           "prices": [_price(-100, "930.0000", "1181.1000", "HUF"), _price(1, "1890.0000", "2400.3000", "HUF")],
           "supplierdatas": [{"supplier_name": "K&K Pneumatik S.R.L.", "supplier_product_id": "KK-QE-038"}]}
RENAMED_LINE = ("VSR 3/8", 'Gyorsleürítő, 3/8"', 1890, 2, 0, 27, 84812090)
EXPECTED_WARNINGS = {"anomaly_source_freshness", "invoice_partners_known", "invoice_items_known",
                     "products_have_known_group", "anomaly_list_price_jumps"}


def _items() -> dict[str, dict]:
    items = {p["product_id"]: copy.deepcopy(p) for p in PRODUCTS if p["product_id"] != MISSING}
    items["VSR 3/8"] = copy.deepcopy(RENAMED)
    return items


def _set_price(item: dict, price_id: str, net: str, gross: str) -> None:
    price = next(p for p in item["prices"] if p["price_id"] == price_id)
    price["net_price"], price["gross_price"] = net, gross


def scenario_files() -> dict[str, list[dict]]:
    p1 = _items()
    p2 = _items()
    _set_price(p2["00.258.0"], "1", "4500.0000", "5715.0000")
    p3 = _items()
    p3["431 MLL"]["category_id"] = "0112"
    _set_price(p3["VSR 1/4"], "1", "2000.0000", "2540.0000")
    p3["PU-8x6-K"]["prices"] = [p for p in p3["PU-8x6-K"]["prices"] if p["price_id"] != "-1"]
    p3["PU-8x6-K"]["category_id"] = "024"
    p3["VSR 3/8"]["product_id"] = "VSR 3/8-N"                     # renamed in ACTUAL: the id stays
    return {"P1": list(p1.values()), "P2": list(p2.values()), "P3": list(p3.values())}


def _anonymise_items(folder, pseudo, items, when, full):
    paths = data_paths()
    real = write_product_export(folder, items)
    anonymise_file("cikk_export", real, paths.inbox, paths.reports, pseudo, full=full, ts=when)


def test_items_build(real_file, tmp_path, pseudo, data_dir, test_db, monkeypatch):
    pytest.importorskip("dbt.cli.main")
    from loader.load import run as load

    invoices = [list(i) for i in samples.INVOICES]
    for invoice in invoices:
        if invoice[0] == "VSz-2026/00101":
            invoice[-1] = [*invoice[-1], RENAMED_LINE]
    monkeypatch.setattr(samples, "INVOICES", [tuple(i) for i in invoices])
    paths = data_paths()
    conn = test_db
    files = scenario_files()
    anonymise_file("partner_export", real_file, paths.inbox, paths.reports, pseudo, full=True)
    header, lines = write_invoice_exports(tmp_path / "invoices")
    anonymise_file("vegszamlak", header, paths.inbox, paths.reports, pseudo)
    anonymise_file("vegszamla_sorok", lines, paths.inbox, paths.reports, pseudo)
    anonymise_file("cikkcsoportok", write_category_export(tmp_path / "groups"), paths.inbox, paths.reports, pseudo)
    _anonymise_items(tmp_path / "p1", pseudo, files["P1"], T1, full=True)
    _anonymise_items(tmp_path / "p3", pseudo, files["P3"], T3, full=True)
    for source in ("partner_export", "vegszamlak", "vegszamla_sorok", "cikkcsoportok", "cikk_export"):
        load(source, conn, paths, echo=False)
    _anonymise_items(tmp_path / "p2", pseudo, files["P2"], T2, full=False)          # the late file
    assert load("cikk_export", conn, paths, echo=False).loaded == 1

    success, run_id = run_dbt(conn, "build", seeds={"source_freshness": FRESHNESS}, settings=AS_OF)
    assert success

    def q(sql: str, *params):
        return conn.execute(sql, params).fetchall()

    warnings = q("select unique_id, failures from meta.dbt_result where run_id = %s and status not in "
                 "('success', 'pass')", run_id)
    assert {uid.split(".")[2] for uid, _ in warnings} == EXPECTED_WARNINGS
    assert all(failures == 1 for _, failures in warnings)
    # each warning stored with its explanation, what to do, and the row it found
    explained = {uid.split(".")[2]: (what, do, sample) for uid, what, do, sample in q(
        "select unique_id, explanation, action, sample from meta.dbt_result where run_id = %s "
        "and status = 'warn'", run_id)}
    assert all(what and do and len(sample) == 1 for what, do, sample in explained.values())
    assert explained["anomaly_source_freshness"][2][0]["source_id"] == "partner_export"

    def code(real: str) -> str:
        return pseudo.item_code(real)

    assert explained["invoice_items_known"][2][0]["item_code"] == code(MISSING)

    def list_price(real_code: str, real_price: str) -> Decimal:
        """The anonymised list price, as the anonymiser computes it (list factor ÷ quantity factor)."""
        return Decimal(pseudo.scaled(real_price, pseudo.list_factor(real_code) / pseudo.quantity_factor(real_code)))

    # storage: each content once, every item of every file observed; the late file stored 1 change
    assert q("""select to_char(exported_at at time zone 'Europe/Budapest', 'MM-DD'), file_kind, record_count, stored_count
                from meta.source_file where source_id = 'cikk_export' order by exported_at""") == [
        ("10-01", "full", 8, 8), ("10-08", "scheduled", 8, 1), ("10-15", "full", 8, 4)]
    assert q("select count(*) from raw.cikk_export") == [(13,)]
    assert q("select count(*) from raw.cikk_export_observation") == [(24,)]

    # A → B → A, although B arrived last
    assert q("""select net_price, to_char(valid_from at time zone 'Europe/Budapest', 'MM-DD'), is_current
                from core.product_price where product_code = %s and price_id = 1 order by valid_from""",
             code("00.258.0")) == [
        (list_price("00.258.0", "3990.0000"), "10-01", False),
        (list_price("00.258.0", "4500.0000"), "10-08", False),
        (list_price("00.258.0", "3990.0000"), "10-15", True)]
    # a price is not a description: one item version; a group move is: two
    assert q("select count(*) from core.product where product_code = %s", code("00.258.0")) == [(1,)]
    assert q("""select version_no, group_code, to_char(valid_from at time zone 'Europe/Budapest', 'YYYY-MM-DD')
                from core.product where product_code = %s order by version_no""", code("431 MLL")) == [
        (1, "0111", "1900-01-01"), (2, "0112", "2026-10-15")]
    # the sale price is over: its last version closes when it disappeared, it has no current row
    assert q("""select to_char(valid_to at time zone 'Europe/Budapest', 'MM-DD'), is_current
                from core.product_price where product_code = %s and price_id = -1""", code("PU-8x6-K")) == [
        ("10-15", False)]

    # invoice lines: the item version on the fulfilment date (431 MLL: 13 Oct v1, from 16 Oct v2)
    versions = dict(q("select version_no, product_key from core.product where product_code = %s", code("431 MLL")))
    assert {r[0] for r in q("""select l.product_key from mart.fact_invoice_line l
                               where l.item_code = %s and l.fulfilment_date < '2026-10-15'""", code("431 MLL"))} == {
        versions[1]}
    assert {r[0] for r in q("""select l.product_key from mart.fact_invoice_line l
                               where l.item_code = %s and l.fulfilment_date > '2026-10-15'""", code("431 MLL"))} == {
        versions[2]}
    # line types: from the item's group (shipping), from its code (Előleg), else goods
    assert dict(q("""select item_code, line_type from mart.fact_invoice_line
                     where item_code in (%s, 'Előleg', %s) group by 1, 2""",
                  code("GLS_szallitas"), code("VSR 1/4"))) == {
        code("GLS_szallitas"): "shipping", "Előleg": "advance_deduction", code("VSR 1/4"): "goods"}
    assert q("select count(*) from mart.fact_invoice_line where product_key is null") == [(0,)]

    # the item no file has: a placeholder, named after its newest invoice line
    assert q("""select product_type, product_name, is_current from mart.dim_product
                where is_placeholder""") == [("goods", pseudo.item_name(MISSING), True)]
    assert q("select product_type from mart.dim_product where product_code = 'Szállítási költség'") == [
        ("shipping",)]                                           # a deprecated item: typed by its code

    # the group tree: names hidden except the kept ones, the path matches, the main group spelled out
    assert q("""select main_group_name, level2_name, group_name from mart.dim_product
                where product_code = %s""", code("VSR 1/4")) == [
        (pseudo.category_name("Alfa Pneumatik"), pseudo.category_name("Szelep"), pseudo.category_name("Gyorsleürítő"))]
    assert q("select group_path from mart.dim_product where product_code = %s", code("GLS_szallitas")) == [
        ("Szolgáltatás » Szállítási költség",)]

    # substitute groups: VSR 1/4 and VSR 1/8 (not an item of ours); a related product (6) is not one
    group = min(code("VSR 1/4"), code("VSR 1/8"), key=str.encode)
    assert q("select substitute_group, substitute_group_size from mart.dim_product where product_code = %s",
             code("VSR 1/4")) == [(group, 2)]
    assert q("select substitute_group from mart.dim_product where product_code = %s", code("431 MLL")) == [
        (None,), (None,)]
    assert dict(q("""select linked_product_code, linked_product_key is not null from mart.bridge_product_link
                     where product_code = %s""", code("VSR 1/4"))) == {code("431 MLL"): True, code("VSR 1/8"): False}

    # the lookup's item page: substitutes are items of ours only (VSR 1/8 is in no file; the deprecated
    # shipping item points to GLS_szallitas), the EUR export price, the costs the margin roles see
    assert q("select substitute_code from lookup.item_substitute where item_code = 'Szállítási költség'") == [
        (code("GLS_szallitas"),)]
    assert q("select item_code from lookup.item_substitute where substitute_code = 'Szállítási költség'") == [
        (code("GLS_szallitas"),)]
    assert q("select count(*) from lookup.item_substitute where item_code = %s", code("VSR 1/4")) == [(0,)]
    assert q("""select i.export_price_eur = p.net_price from lookup.item i
                join core.product_price p on p.product_code = i.item_code and p.price_id = 8 and p.is_current
                where i.item_code = %s""", code("VSR 1/4")) == [(True,)]
    assert q("""select m.weighted_average_cost = c.weighted_average_cost, m.last_purchase_price = b.net_price,
                       m.list_margin_share = round((l.net_price - c.weighted_average_cost) / l.net_price, 4)
                from lookup_margin.item_margin m
                join core.product_cost c on c.product_code = m.item_code and c.is_current
                join core.product_price b on b.product_code = m.item_code and b.price_id = -100 and b.is_current
                join core.product_price l on l.product_code = m.item_code and l.price_id = 1 and l.is_current
                where m.item_code = %s""", code("VSR 1/4")) == [(True, True, True)]
    # 431 MLL was never bought at a known average: its list margin is on the last purchase price
    assert q("""select weighted_average_cost is null, list_margin_share is not null from lookup_margin.item_margin
                where item_code = %s""", code("431 MLL")) == [(True, True)]
    assert q("""select weighted_average_cost, last_purchase_price, list_margin_share from lookup_margin.item_margin
                where item_code = %s""", code(MISSING)) == [(None, None, None)]          # a placeholder

    # prices in the mart: list and sale prices only, never the purchase price; a sale price is named
    # after its price column
    assert q("select count(*) from mart.fact_product_price where price_id = -100") == [(0,)]
    assert q("""select price_column_name, is_sale_price from mart.fact_product_price
                where product_code = %s and price_id = -1""", code("PU-8x6-K")) == [
        (q("select price_column_name from core.price_column where price_id = 1")[0][0], True)]

    # a renamed item: ACTUAL kept its internal id, so the old code belongs to today's code. The line
    # keeps the code it was invoiced with and the version it sold as; its sales count for today's
    # code, the lookup lists only today's code, and the old code is searchable on it
    old, new = code("VSR 3/8"), code("VSR 3/8-N")
    assert q("select old_code, product_code, found_by from core.product_rename") == [(old, new, "item_file")]
    assert q("""select distinct current_product_code from mart.dim_product
                where product_code in (%s, %s)""", old, new) == [(new,)]
    assert q("""select l.product_code, p.product_code from mart.fact_invoice_line l
                join mart.dim_product p using (product_key) where l.item_code = %s""", old) == [(new, old)]
    assert q("select item_code, former_codes from lookup.item where item_code in (%s, %s)", old, new) == [
        (new, [old])]
    assert q("select distinct item_code from lookup.item_month where item_code in (%s, %s)", old, new) == [(new,)]

    # reconciliation: every loaded item has one current version, in core and in the mart
    assert q("select count(*) from mart.dim_product where is_current and not is_placeholder") == [(9,)]


def test_anomaly_checks(test_db):
    """The anomaly checks on hand-made file records: a full file that shrank, a range file far below
    the usual records per day (a quiet single day is not compared), a source whose newest file is
    older than its limit (FRESHNESS: the item file is 5 days old, the partner file 2.5). The limits
    on volume are TEST_SETTINGS': 90 % of the previous full file, a third of the usual per day."""
    pytest.importorskip("dbt.cli.main")
    from tools.migrate import migrate

    conn = test_db
    migrate(conn, echo=False)
    run_id = conn.execute("insert into meta.pipeline_run (component) values ('test') returning run_id").fetchone()[0]
    files = [   # source, kind, exported_at, range, records
        ("partner_export", "full", "2026-10-01 08:00+02", None, None, 1000),
        ("partner_export", "full", "2026-10-15 08:00+02", None, None, 850),          # < 90 %
        *[("vegszamlak", "range", f"2026-10-{d + 6:02d} 18:00+02", f"2026-10-{d:02d}", f"2026-10-{d + 6:02d}", 70)
          for d in (1, 2, 3, 4)],
        ("vegszamlak", "range", "2026-10-11 18:00+02", "2026-10-11", "2026-10-11", 0),  # one quiet day
        ("vegszamlak", "range", "2026-10-17 18:00+02", "2026-10-11", "2026-10-17", 20),  # 2.9 a day < 10 / 3
        ("cikk_export", "full", "2026-10-12 06:00+02", None, None, 100),                # 5 days old
    ]
    for n, (source, kind, exported, range_from, range_to, records) in enumerate(files):
        conn.execute("""insert into meta.source_file (run_id, source_id, file_name, file_sha256, file_kind,
                        exported_at, range_from, range_to, record_count, stored_count)
                        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                     (run_id, source, f"file{n}", f"{n:064d}", kind, exported, range_from, range_to, records, records))

    checks = ["anomaly_full_file_volume", "anomaly_range_file_volume", "anomaly_source_freshness"]
    success, dbt_run = run_dbt(conn, "build", "--select", *checks, seeds={"source_freshness": FRESHNESS},
                               settings={"as_of": "2026-10-17 20:00+02"})
    assert success
    results = dict(conn.execute("select unique_id, failures from meta.dbt_result where run_id = %s "
                                "and resource_type = 'test'", (dbt_run,)).fetchall())
    found = {uid.split(".")[2]: failures for uid, failures in results.items()}
    assert {check: found.get(check) for check in checks} == {check: 1 for check in checks}
    samples = {uid.split(".")[2]: sample for uid, sample in conn.execute(
        "select unique_id, sample from meta.dbt_result where run_id = %s and status = 'warn'", (dbt_run,))}
    assert samples["anomaly_source_freshness"][0]["source_id"] == "cikk_export"
