"""dbt on stock and supplier orders (slice 5), against Postgres: needs BI_TEST_DSN (see test_db in
tests/conftest.py).

Scenario (tests/stock_samples.py), anonymised as in the university phase, with the invented
partners, invoices and two item files:
  items    I1 full 2026-10-01; I2 scheduled 2026-11-02, VSR 1/4's weighted average cost 612.17 → 650
  stock    complete files at 18:00 on 30 Oct, 31 Oct, 3 Nov and 2 Nov (loaded last): VSR 1/4 10 → 8 → 6
           → 8; PU-8x6-K missing from 3 Nov (no longer exported); 00.258.0 0 → 12 on 3 Nov; two codes
           no item file has (one in every file, one new on 3 Nov)
  orders   open supplier orders on 30 Oct and 3 Nov: 00.258.0's 50 arrived in between
  confirm  one confirmation file (staging only)
00.349.0 is sold but in no item or stock file. Expected warnings: the unknown partner and item of the
invoices, the item sold without stock data, the two stock codes no item file has.
"""
from __future__ import annotations

import copy
from datetime import date, datetime
from decimal import Decimal

import pytest

from anonymiser.anonymise import anonymise_file
from common.settings import LOCAL_TZ, data_paths
from tests.conftest import run_dbt
from tests.invoice_samples import write_invoice_exports
from tests.product_samples import PRODUCTS, write_category_export, write_product_export
from tests.stock_samples import (CONFIRMATION, FREE_ORDERS, NEW_CODE, STOCK, UNKNOWN_CODE, write_confirmation_export,
                                 write_free_order_export, write_stock_export)

MISSING = "00.349.0"
EXPECTED_WARNINGS = {"invoice_partners_known", "invoice_items_known", "products_sold_without_stock",
                     "stock_items_known"}


def _at(day: str, hour: int = 18) -> datetime:
    return datetime.fromisoformat(day).replace(hour=hour, tzinfo=LOCAL_TZ)


def _items(cost_vsr: str | None = None) -> list[dict]:
    items = [copy.deepcopy(p) for p in PRODUCTS if p["product_id"] != MISSING]
    if cost_vsr:
        next(p for p in items if p["product_id"] == "VSR 1/4")["weighted_average_price"] = cost_vsr
    return items


def test_stock_build(real_file, tmp_path, pseudo, data_dir, test_db):
    pytest.importorskip("dbt.cli.main")
    from loader.load import run as load

    paths = data_paths()
    conn = test_db

    def anonymise(source, path, when, full=False):
        anonymise_file(source, path, paths.inbox, paths.reports, pseudo, full=full, ts=when)

    anonymise_file("partner_export", real_file, paths.inbox, paths.reports, pseudo, full=True)
    header, lines = write_invoice_exports(tmp_path / "invoices")
    anonymise_file("vegszamlak", header, paths.inbox, paths.reports, pseudo)
    anonymise_file("vegszamla_sorok", lines, paths.inbox, paths.reports, pseudo)
    anonymise_file("cikkcsoportok", write_category_export(tmp_path / "groups"), paths.inbox, paths.reports, pseudo)
    anonymise("cikk_export", write_product_export(tmp_path / "i1", _items()), _at("2026-10-01", 6), full=True)
    anonymise("cikk_export", write_product_export(tmp_path / "i2", _items("650.0000")), _at("2026-11-02", 6))
    for name in ("S1", "S2", "S3"):
        day, stock = STOCK[name]
        anonymise("keszlet_export", write_stock_export(tmp_path / name, stock), _at(day))
    for name, (day, orders) in FREE_ORDERS.items():
        anonymise("szabad_szr_export", write_free_order_export(tmp_path / name, orders), _at(day))
    anonymise("visszaigazolas", write_confirmation_export(tmp_path / "c", CONFIRMATION), _at("2026-11-03", 7))
    for source in ("partner_export", "vegszamlak", "vegszamla_sorok", "cikkcsoportok", "cikk_export", "keszlet_export",
                   "szabad_szr_export", "visszaigazolas"):
        load(source, conn, paths, echo=False)
    day, stock = STOCK["S4"]                                                     # the late file
    anonymise("keszlet_export", write_stock_export(tmp_path / "S4", stock), _at(day))
    assert load("keszlet_export", conn, paths, echo=False).loaded == 1

    success, run_id = run_dbt(conn, "build", "--exclude", "anomaly_source_freshness")
    assert success

    def q(sql: str, *params):
        return conn.execute(sql, params).fetchall()

    def code(real: str) -> str:
        return pseudo.item_code(real)

    def qty(real: str, value) -> Decimal:
        return Decimal(value) * pseudo.quantity_factor(real)

    def cost(real: str, value: str) -> Decimal:
        return Decimal(pseudo.scaled(value, pseudo.cost_factor(real) / pseudo.quantity_factor(real)))

    warnings = dict(q("select unique_id, sample from meta.dbt_result where run_id = %s and status not in "
                      "('success', 'pass')", run_id))
    assert {uid.split(".")[2] for uid in warnings} == EXPECTED_WARNINGS
    sample = {uid.split(".")[2]: s for uid, s in warnings.items()}
    assert [r["product_code"] for r in sample["products_sold_without_stock"]] == [code(MISSING)]
    assert {r["product_code"] for r in sample["stock_items_known"]} == {code(UNKNOWN_CODE), code(NEW_CODE)}
    assert q("select count(*) from audit.products_sold_without_stock") == [(1,)]

    # every file of a full source is recorded as full; raw keeps every line of every file
    assert q("""select source_id, file_kind, count(*) from meta.source_file
                where source_id in ('keszlet_export', 'szabad_szr_export', 'visszaigazolas') group by 1, 2
                order by 1""") == [("keszlet_export", "full", 4), ("szabad_szr_export", "full", 2),
                                   ("visszaigazolas", "full", 1)]
    assert q("select count(*) from raw.keszlet_export") == [(20,)]

    # history: one version per change, in export order although 2 Nov arrived last
    def versions(table: str, real: str, *columns: str):
        return q(f"""select {', '.join(columns)}, to_char(valid_from at time zone 'Europe/Budapest', 'MM-DD'),
                            is_current
                     from core.{table} where product_code = %s order by valid_from""", code(real))

    assert versions("stock_level", "VSR 1/4", "quantity") == [
        (qty("VSR 1/4", 10), "10-30", False), (qty("VSR 1/4", 8), "10-31", False),
        (qty("VSR 1/4", 6), "11-02", False), (qty("VSR 1/4", 8), "11-03", True)]
    assert versions("stock_level", "PU-8x6-K", "is_tracked", "quantity") == [
        (True, qty("PU-8x6-K", 120), "10-30", False), (False, None, "11-03", True)]   # gone from the export
    assert versions("free_supplier_order", "00.258.0", "quantity") == [
        (qty("00.258.0", 50), "10-30", False), (0, "11-03", True)]                  # the order arrived
    assert q("select count(*) from core.stock_level") == [(11,)]                    # 20 lines, 11 versions
    assert versions("product_cost", "VSR 1/4", "weighted_average_cost") == [
        (cost("VSR 1/4", "612.1700"), "10-01", False), (cost("VSR 1/4", "650.0000"), "11-02", True)]

    # now: every current item, tracked or not; the codes no item file has are placeholders
    now = {r[0]: r[1:] for r in q("""select product_code, is_stock_tracked, stock_qty, stock_since,
                                            free_order_qty, last_sale_date from mart.fact_stock_current""")}
    assert now[code("VSR 1/4")] == (True, qty("VSR 1/4", 8), date(2026, 11, 3), qty("VSR 1/4", 20),
                                     date(2026, 10, 17))
    assert now[code("PU-8x6-K")] == (False, None, None, 0, None)
    assert now[code("00.258.0")][:4] == (True, qty("00.258.0", 12), date(2026, 11, 3), 0)
    assert now[code(MISSING)] == (False, None, None, 0, date(2026, 10, 17))
    assert now[code(UNKNOWN_CODE)][:2] == (True, qty(UNKNOWN_CODE, "7.5"))   # read from 7,5
    assert q("""select product_code, product_name, product_type from mart.dim_product
                where is_placeholder and product_code <> %s order by 1""", code(MISSING)) == sorted(
        [(code(UNKNOWN_CODE), None, "goods"), (code(NEW_CODE), None, "goods")])
    assert {r[0] for r in q("select stock_known_at from mart.fact_stock_current")} == {_at("2026-11-03")}

    # month ends: 31 Oct (closed) and the newest day, 3 Nov; valued at that day's cost and list price
    month = {(r[0], r[1]): r[2:] for r in q("""select snapshot_date, product_code, is_month_closed, stock_qty,
                                                      cost_source, unit_cost_huf, value_cost_huf, value_list_huf
                                               from mart_margin.fact_stock_month_end""")}
    assert {(d, closed) for (d, _), (closed, *_) in month.items()} == {(date(2026, 10, 31), True),
                                                                        (date(2026, 11, 3), False)}
    assert len(month) == 10                                     # PU-8x6-K is not tracked on 3 Nov; VSR 1/8 is new
    vsr = code("VSR 1/4")
    list_vsr = Decimal(pseudo.scaled("1234.0000", pseudo.list_factor("VSR 1/4") / pseudo.quantity_factor("VSR 1/4")))
    assert month[(date(2026, 10, 31), vsr)] == (True, qty("VSR 1/4", 8), "weighted_avg", cost("VSR 1/4", "612.1700"),
                                                qty("VSR 1/4", 8) * cost("VSR 1/4", "612.1700"), qty("VSR 1/4", 8) * list_vsr)
    assert month[(date(2026, 11, 3), vsr)][2:4] == ("weighted_avg", cost("VSR 1/4", "650.0000"))
    assert month[(date(2026, 11, 3), code("431 MLL"))][2:4] == ("last_purchase", cost("431 MLL", "3810.5000"))
    assert month[(date(2026, 11, 3), code(UNKNOWN_CODE))][2:6] == ("none", None, None, None)

    # confirmations: staging only
    assert q("select count(*), count(distinct order_number), min(confirmed_date) from "
             "staging.stg_supplier_order_confirmation") == [(3, 2, date(2026, 11, 2))]
    assert q("select count(*) from information_schema.tables where table_name like '%%confirmation%%' "
             "and table_schema in ('core', 'mart', 'mart_margin')") == [(0,)]
