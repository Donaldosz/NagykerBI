"""dbt on the customer concentration tables (dashboard 3.2): mart.fact_customer_concentration_annual
and mart_margin.fact_customer_margin_concentration_annual, against Postgres: needs BI_TEST_DSN (see
test_db in tests/conftest.py).

Invented invoices loaded as ACTUAL writes them: copies of VSz-2026/00101 (invoice_copies: the same
revenue and margin each, unless the costs below change) for invented partners, and the sample
storno pair VSz-2026/00104–00105 of 00003, in one range file from 1 Jul 2024 to 19 Oct 2026. No
partner file is loaded: every partner is a placeholder. The periods: 2025, the only whole year that
is over (2024 starts on 1 Jul, 2026 is not over), and the last 12 months, 20 Oct 2025 – 19 Oct 2026.
Purchases per period:

           2025  last 12 months
  20001       5   2              its purchase of 10 Nov 2025 is in both periods
  20002       3   -              ties with 20003 in 2025: 20002 first (byte order)
  20003       3   -              its lines have no cost: revenue, but no margin row
  20004       1   1              on 1 Dec 2025, in both; costs above its prices: a negative margin
  20005       -   3
  20006       -   -              only in Aug 2024: in no period
  00003       -   -              only the storno pair: no purchase
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from tests.conftest import run_dbt
from tests.invoice_samples import HEADER_COLUMNS, LINE_COLUMNS, invoice_copies, invoice_rows, write_invoice_exports

PERIOD = (date(2024, 7, 1), date(2026, 10, 19))      # the range file
YEAR = date(2025, 12, 31)                             # period_end of 2025
LAST_12 = PERIOD[1]                                   # period_end of the last 12 months
PURCHASES = {
    "20001": [date(2025, m, 10) for m in (3, 4, 5, 6, 11)] + [date(2026, 6, 10)],
    "20002": [date(2025, m, 10) for m in (2, 5, 8)],
    "20003": [date(2025, m, 20) for m in (2, 5, 8)],
    "20004": [date(2025, 12, 1)],
    "20005": [date(2026, m, 15) for m in (1, 4, 7)],
    "20006": [date(2024, 8, 10)],
}
NO_COST = "20003"
LOSS = "20004"
LOSS_COSTS = {"VSR 1/4": 2000, "431 MLL": 6000}      # Mérlegelt átlagár, above the prices (987.2, 5410)
STORNO_PAIR = ("VSz-2026/00104", "VSz-2026/00105")
TOLERANCE = Decimal("1e-15")


def _exports(folder) -> None:
    headers, lines = invoice_copies([(d, p) for p, days in PURCHASES.items() for d in days])
    head, line = ({n: cols.index(n) for n in cols} for cols in (HEADER_COLUMNS, LINE_COLUMNS))
    partner_of = {h[head["Bizonylatszám"]]: h[head["Partnerkód"]] for h in headers}
    for row in lines:
        partner = partner_of[row[line["Bizonylatszám"]]]
        if partner == NO_COST:
            row[line["Utolsó besz.ár"]] = row[line["Mérlegelt átlagár"]] = 0
        elif partner == LOSS and row[line["Cikkszám"]] in LOSS_COSTS:
            row[line["Mérlegelt átlagár"]] = LOSS_COSTS[row[line["Cikkszám"]]]
    sample_headers, sample_lines = invoice_rows()
    headers += [h for h in sample_headers if h[head["Bizonylatszám"]] in STORNO_PAIR]
    lines += [row for row in sample_lines if row[line["Bizonylatszám"]] in STORNO_PAIR]
    write_invoice_exports(folder, period=PERIOD, header_rows=headers, line_rows=lines)


def _close(values, expected) -> bool:
    return len(values) == len(expected) and all(abs(v - e) <= TOLERANCE for v, e in zip(values, expected))


def test_customer_concentration(tmp_path, data_dir, test_db):
    pytest.importorskip("dbt.cli.main")
    from common.settings import data_paths
    from loader.load import run as load

    paths = data_paths().ensure()
    _exports(paths.inbox)
    for source in ("vegszamlak", "vegszamla_sorok"):
        assert load(source, test_db, paths, echo=False).loaded == 1
    success, run_id = run_dbt(test_db, "build", "--exclude", "anomaly_source_freshness")
    assert success
    not_passed = {uid.split(".")[2] for (uid,) in test_db.execute(
        "select unique_id from meta.dbt_result where run_id = %s and status not in ('success', 'pass')", (run_id,))}
    assert "customer_concentration_reconciles" not in not_passed

    def column(sql: str, *params) -> list:
        return [r[0] for r in test_db.execute(sql, params).fetchall()]

    def invoice_sum(table: str, measure: str, partner: str, filter_: str = "") -> Decimal:
        """One copy's revenue or margin: the partner's first invoice."""
        first = column("select min(invoice_number) from core.invoice where partner_code = %s", partner)[0]
        return column(f"select sum({measure}) from {table} where invoice_number = %s {filter_}", first)[0]

    # the periods: 2025 and the last 12 months; not 2024 (the files start on 1 Jul) nor 2026 (not over)
    assert test_db.execute("""select distinct period_end, is_last_12_months
                              from mart.fact_customer_concentration_annual order by 1""").fetchall() == [
        (YEAR, False), (LAST_12, True)]
    assert column("select count(*) from mart.fact_customer_concentration_annual where customer_key is null") == [0]

    # revenue: the ranks (a tie by partner code), each customer's part, the running part, the x axis
    revenue = invoice_sum("core.invoice", "revenue_huf", "20001")
    rows = test_db.execute("""select partner_code, revenue_huf, revenue_rank, revenue_share_of_total,
                                     revenue_cumulative_share, customer_cumulative_share
                              from mart.fact_customer_concentration_annual
                              where period_end = %s order by revenue_rank""", (YEAR,)).fetchall()
    assert [(r[0], r[1], r[2]) for r in rows] == [
        ("20001", 5 * revenue, 1), ("20002", 3 * revenue, 2), ("20003", 3 * revenue, 3), ("20004", revenue, 4)]
    assert _close([r[3] for r in rows], [Decimal(n) / 12 for n in (5, 3, 3, 1)])
    assert _close([r[4] for r in rows], [Decimal(n) / 12 for n in (5, 8, 11, 12)])
    assert [r[5] for r in rows] == [Decimal("0.25"), Decimal("0.5"), Decimal("0.75"), 1]
    assert [r[4] for r in rows][-1] == 1
    assert column("""select partner_code from mart.fact_customer_concentration_annual
                     where period_end = %s order by revenue_rank""", LAST_12) == ["20005", "20001", "20004"]
    assert _close(column("""select revenue_cumulative_share from mart.fact_customer_concentration_annual
                            where period_end = %s order by revenue_rank""", LAST_12),
                  [Decimal(n) / 6 for n in (3, 5, 6)])
    # the 80 % card: the smallest rank whose running part reaches 0.8
    assert column("""select min(revenue_rank) from mart.fact_customer_concentration_annual
                     where period_end = %s and revenue_cumulative_share >= 0.8""", YEAR) == [3]

    # margin: only customers with lines in the margin; a negative margin ranks last, the running
    # part passes 1 before it, and ends at exactly 1
    margin = invoice_sum("mart_margin.fact_margin_line", "margin_huf", "20001", "and in_margin")
    loss = invoice_sum("mart_margin.fact_margin_line", "margin_huf", LOSS, "and in_margin")
    in_margin = invoice_sum("mart_margin.fact_margin_line", "revenue_in_margin_huf", "20001", "and in_margin")
    assert loss < 0 < margin
    rows = test_db.execute("""select partner_code, margin_huf, revenue_in_margin_huf, margin_rank,
                                     margin_share_of_total, margin_cumulative_share, customer_cumulative_share
                              from mart_margin.fact_customer_margin_concentration_annual
                              where period_end = %s order by margin_rank""", (YEAR,)).fetchall()
    total = 8 * margin + loss
    assert [(r[0], r[1], r[2], r[3]) for r in rows] == [
        ("20001", 5 * margin, 5 * in_margin, 1), ("20002", 3 * margin, 3 * in_margin, 2),
        ("20004", loss, in_margin, 3)]
    assert _close([r[4] for r in rows], [5 * margin / total, 3 * margin / total, loss / total])
    assert _close([r[5] for r in rows], [5 * margin / total, 8 * margin / total, 1])
    assert rows[1][5] > 1 and rows[2][4] < 0 and rows[2][5] == 1
    assert _close([r[6] for r in rows], [Decimal(n) / 3 for n in (1, 2, 3)])
    assert column("""select partner_code from mart_margin.fact_customer_margin_concentration_annual
                     where period_end = %s order by margin_rank""", LAST_12) == ["20005", "20001", "20004"]
    assert column("""select count(*) from mart_margin.fact_customer_margin_concentration_annual
                     where partner_code in ('20003', '20006', '00003')""") == [0]

    # the reconciliation stops the build when a customer goes missing
    test_db.execute("delete from mart.fact_customer_concentration_annual where partner_code = '20002'")
    success, run_id = run_dbt(test_db, "test", "--select", "customer_concentration_reconciles")
    assert not success
    sample = test_db.execute("select sample from meta.dbt_result where run_id = %s", (run_id,)).fetchone()[0]
    assert [r["period_end"] for r in sample] == [str(YEAR)]
