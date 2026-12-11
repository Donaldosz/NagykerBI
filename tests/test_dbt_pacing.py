"""dbt on the revenue target (mart.fact_revenue_pacing), against Postgres: needs BI_TEST_DSN (see
test_db in tests/conftest.py).

Two scenarios with the invented invoices, anonymised as in the university phase, each with its own
revenue targets (TARGETS; the seed file is not read):
  history    copies of VSz-2026/00101 (the same revenue each) on 28 and 29 Feb 2024, on the 15th of
             every month of 2025 and once more on 16 Dec 2025, then the 2026 sample invoices. 2024
             has no target. 2025 has a target but no full year before it, so its months get it by
             their weekdays; 2025 is the only full year, so it gives 2026's monthly shares: 1/13 a
             month, 2/13 for December.
  2026 only  the sample invoices and a 2026 target: no full year, so the months get it by their weekdays.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from tests.conftest import seed_rows
from tests.invoice_samples import HEADER_COLUMNS, LINE_COLUMNS, invoice_rows, write_invoice_exports
from tests.test_dbt_invoices import _load_and_build

SOURCE_INVOICE = "VSz-2026/00101"
FEB_2024 = [("VSz-2024/00001", "2024.02.28."), ("VSz-2024/00002", "2024.02.29.")]
YEAR_2025 = [(f"VSz-2025/{m:05d}", f"2025.{m:02d}.15.") for m in range(1, 13)] + [("VSz-2025/00013", "2025.12.16.")]
TOLERANCE = Decimal("0.000001")
TARGETS = {2025: Decimal(600_000_000), 2026: Decimal(1_200_000_000)}      # invented; 2024 has none


def _copies(dated: list[tuple[str, str]]) -> tuple[list[list], list[list]]:
    """Copies of SOURCE_INVOICE under other numbers, issued and fulfilled on other days."""
    headers, lines = invoice_rows()
    col = {name: HEADER_COLUMNS.index(name) for name in HEADER_COLUMNS}
    number = LINE_COLUMNS.index("Bizonylatszám")
    header = next(h for h in headers if h[col["Bizonylatszám"]] == SOURCE_INVOICE)
    out_headers, out_lines = [], []
    for new_number, day in dated:
        h = list(header)
        h[col["Bizonylatszám"]] = new_number
        h[col["Kiállítás"]] = h[col["Teljesítés"]] = h[col["Esedékes"]] = day
        h[col["Létrehozva"]] = f"{day} 10:15:00"
        out_headers.append(h)
        out_lines += [[new_number if i == number else v for i, v in enumerate(line)]
                      for line in lines if line[number] == SOURCE_INVOICE]
    return out_headers, out_lines


def _weekdays(year: int, month: int | None = None) -> int:
    day, n = date(year, month or 1, 1), 0
    while day.year == year and (month is None or day.month == month):
        n += day.weekday() < 5
        day += timedelta(days=1)
    return n


def _query(conn):
    def q(sql: str, *params):
        return conn.execute(sql, params).fetchall()
    return q


def _close(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= TOLERANCE * max(abs(b), 1)


def test_pacing_with_history(real_file, tmp_path, pseudo, data_dir, test_db):
    pytest.importorskip("dbt.cli.main")
    conn = test_db
    h24, l24 = _copies(FEB_2024)
    h25, l25 = _copies(YEAR_2025)
    exports = [write_invoice_exports(tmp_path / "2024", (date(2024, 1, 1), date(2024, 12, 31)), h24, l24),
               write_invoice_exports(tmp_path / "2025", (date(2025, 1, 1), date(2026, 10, 12)), h25, l25),
               write_invoice_exports(tmp_path / "2026")]                      # 13–19 Oct 2026
    assert set(_load_and_build(real_file, pseudo, conn, exports,
                               seeds={"revenue_target": seed_rows("year target_huf", *TARGETS.items())})) == {
        "invoice_partners_known"}
    q = _query(conn)
    target = TARGETS[2026]
    revenue = q("select revenue_huf from mart.fact_invoice where invoice_number = %s",
                pseudo.document_number("VSz-2025/00001", whole=True))[0][0]      # every copy's revenue

    assert q("select year, count(*) from mart.fact_revenue_pacing group by 1 order by 1") == [
        (2024, 366), (2025, 365), (2026, 365)]
    # a year without a target: no target on any day
    assert q("select count(*) from mart.fact_revenue_pacing where year = 2024 and (target_huf is not null "
             "or year_target_huf is not null)") == [(0,)]
    # 2025: no full year before it, so by its weekdays
    month_2025 = dict(q("select extract(month from date_day)::int, sum(target_huf) from mart.fact_revenue_pacing "
                        "where year = 2025 group by 1"))
    assert all(_close(month_2025[m], TARGETS[2025] * _weekdays(2025, m) / _weekdays(2025)) for m in range(1, 13))

    # the target: all of it, by 2025's monthly shares, equally on weekdays, nothing at weekends
    month = dict(q("select extract(month from date_day)::int, sum(target_huf) from mart.fact_revenue_pacing "
                   "where year = 2026 group by 1"))
    assert _close(sum(month.values()), target)
    assert _close(month[12], target * 2 / 13) and all(_close(month[m], target / 13) for m in range(1, 12))
    assert q("""select count(distinct target_huf) from mart.fact_revenue_pacing
                where year = 2026 and extract(month from date_day) = 3 and extract(isodow from date_day) < 6""") == [(1,)]
    assert q("""select sum(target_huf) from mart.fact_revenue_pacing
                where year = 2026 and extract(isodow from date_day) > 5""") == [(0,)]
    assert q("select distinct year_target_huf from mart.fact_revenue_pacing where year = 2026") == [(target,)]

    # last year by calendar day: 29 Feb 2024 lands on 28 Feb 2025, so every day counts once
    ly = dict(q("""select to_char(date_day, 'YYYY-MM-DD'), revenue_ly_huf from mart.fact_revenue_pacing
                   where date_day in ('2025-02-28', '2025-03-01', '2026-12-15', '2026-12-16', '2024-02-29')"""))
    assert ly == {"2025-02-28": 2 * revenue, "2025-03-01": 0, "2026-12-15": revenue, "2026-12-16": revenue,
                  "2024-02-29": None}
    assert q("select revenue_ly_ytd_huf from mart.fact_revenue_pacing where date_day = '2025-12-31'") == [
        (2 * revenue,)]

    # known up to the last day of the invoice files; the headline measures to the last complete week
    assert q("select date_day from mart.fact_revenue_pacing where is_pacing_date order by 1") == [
        (date(2024, 12, 31),), (date(2025, 12, 31),), (date(2026, 10, 18),)]          # 19 Oct is a Monday
    assert q("""select date_day, is_known, revenue_huf is null, revenue_ytd_huf is null from mart.fact_revenue_pacing
                where date_day in ('2026-10-19', '2026-10-20') order by 1""") == [
        (date(2026, 10, 19), True, False, False), (date(2026, 10, 20), False, True, True)]
    assert q("""select p.revenue_ytd_huf = (select sum(revenue_huf) from mart.fact_invoice
                                            where extract(year from fulfilment_date) = 2026)
                from mart.fact_revenue_pacing p where date_day = '2026-10-19'""") == [(True,)]


def test_pacing_without_history(real_file, tmp_path, pseudo, data_dir, test_db):
    pytest.importorskip("dbt.cli.main")
    conn = test_db
    target = TARGETS[2026]
    assert set(_load_and_build(real_file, pseudo, conn, [write_invoice_exports(tmp_path / "a")],
                               seeds={"revenue_target": seed_rows("year target_huf", (2026, target))})) == {
        "invoice_partners_known"}
    q = _query(conn)
    month = dict(q("select extract(month from date_day)::int, sum(target_huf) from mart.fact_revenue_pacing "
                   "group by 1"))
    assert all(_close(month[m], target * _weekdays(2026, m) / _weekdays(2026)) for m in range(1, 13))
    assert q("select count(*) from mart.fact_revenue_pacing where revenue_ly_huf is not null") == [(0,)]
