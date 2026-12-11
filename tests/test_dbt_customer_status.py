"""dbt on the customer status per month (mart.fact_customer_status_month, dashboards 3.1 and 3.3)
and the relative columns of mart.dim_date, against Postgres: needs BI_TEST_DSN (see test_db in
tests/conftest.py).

Invented invoices loaded as ACTUAL writes them (the anonymiser would permute the numbers and the
partner codes): copies of VSz-2026/00101 (the same revenue each) for invented partners on the days
below, plus the sample invoices of 13–19 Oct 2026, in two range files as they arrive day by day:
first up to 30 Sep 2026 (the reference day a month end: the newest row is the closed September),
then 1–19 Oct (the reference day mid-month: the newest row counts to 19 Oct, to the day). No
partner file is loaded, so every partner is a placeholder. The first purchase is in Jan 2023, so
the rows run from Jan 2025, each closed month ending on its last day. In Sep 2026 the window is
Oct 2025–Sep 2026 and the one before it Oct 2024–Sep 2025; on 19 Oct 2026 the window is
20 Oct 2025 – 19 Oct 2026 and the one before it 20 Oct 2024 – 19 Oct 2025:
  10001  new                twice in 2026
  10002  reactivated        twice in 2023 (lapsed_occasional until Jul 2025, then no row), back in 2026
  10003  retained           every month on the 15th, Jan 2023 to Oct 2026
  10004  retained           every four months: rare but regular, never overdue
  10005  retained, overdue  every 14 days from Jun 2025 to the end of Jun 2026, then silent
  10006  lost               three times, the last in May 2025
  10007  lapsed_occasional  once, in Mar 2025
  10008  lost               its last purchase on 30 Sep 2025: retained in Aug 2026 (declining: two
                            purchases in the window before, one in its window), lost in Sep
  10009  retained, stable   monthly on the 25th, ten times to Jul 2025, eleven from Oct 2025 to Aug
                            2026: exactly +10 %, the edge of stable
  10010  -                  once, in Feb 2023: a row in Jan 2025 only (Jan 2023 is in no window)
  10011  new                once, on 25 Oct 2025: in the window of 19 Oct 2026, counted to the day
                            (by calendar months it would fall in the one before: lapsed_occasional)
  00003  -                  only a storno pair (VSz-2026/00104 cancelled by 00105): never a row
The status settings are TEST_SETTINGS' (tests/conftest.py): 12-month windows, at most 2 purchases for
lapsed_occasional, the usual gap over 24 months from at least 4 purchase days, overdue after 3 × that
gap and at least 30 days, growth beyond ±10 %.
"""
from __future__ import annotations

import statistics
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from tests.conftest import run_dbt
from tests.invoice_samples import HEADER_COLUMNS, LINE_COLUMNS, invoice_copies, invoice_rows, write_invoice_exports

SOURCE_INVOICE = "VSz-2026/00101"
MONTH_END = date(2026, 9, 30)          # the first file's last day
KNOWN_UNTIL = date(2026, 10, 19)       # the second file's


def _every(first: date, last: date, *, days: int = 0, months: int = 0) -> list[date]:
    out, k = [], 0
    while True:
        if days:
            day = first + timedelta(days=days * k)
        else:
            m = first.month - 1 + months * k
            day = date(first.year + m // 12, m % 12 + 1, first.day)
        if day > last:
            return out
        out.append(day)
        k += 1


PURCHASES = {
    "10001": [date(2026, 3, 10), date(2026, 6, 10)],
    "10002": [date(2023, 5, 15), date(2023, 8, 15), date(2026, 2, 10)],
    "10003": _every(date(2023, 1, 15), KNOWN_UNTIL, months=1),
    "10004": _every(date(2023, 1, 20), KNOWN_UNTIL, months=4),
    "10005": _every(date(2025, 6, 2), date(2026, 6, 30), days=14),
    "10006": [date(2024, 11, 5), date(2025, 2, 5), date(2025, 5, 5)],
    "10007": [date(2025, 3, 12)],
    "10008": [date(2025, 1, 10), date(2025, 5, 10), date(2025, 9, 30)],
    "10010": [date(2023, 2, 1)],
    "10011": [date(2025, 10, 25)],
    "10009": (_every(date(2024, 10, 25), date(2025, 7, 25), months=1)
              + _every(date(2025, 10, 25), date(2026, 8, 25), months=1)),
}


def _month_end(year: int, month: int) -> date:
    return date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)


def _exports(folder, period: tuple[date, date]) -> tuple:
    """The invoices of one period: for every purchase above in it, a copy of SOURCE_INVOICE, and the
    sample invoices (13–19 Oct 2026) if it holds them. Copies are numbered over all purchases, so
    both files number them as one export would."""
    headers, lines = invoice_rows()
    copies, copy_lines = invoice_copies([(d, p) for p, days in PURCHASES.items() for d in days], SOURCE_INVOICE)
    number = LINE_COLUMNS.index("Bizonylatszám")
    issued = HEADER_COLUMNS.index("Kiállítás")
    rows = [h for h in copies if period[0] <= datetime.strptime(h[issued], "%Y.%m.%d.").date() <= period[1]]
    rows += headers if period[0] <= KNOWN_UNTIL <= period[1] else []
    numbers = {h[HEADER_COLUMNS.index("Bizonylatszám")] for h in rows}
    return write_invoice_exports(folder, period=period, header_rows=rows,
                                 line_rows=[line for line in lines + copy_lines if line[number] in numbers])


def _usual_gap(partner: str, month: date) -> Decimal:
    """The median gap between purchase days with both days in the 24 months up to month."""
    start = date(month.year - 2 + (month.month == 12), month.month % 12 + 1, 1)
    end = date(month.year + (month.month == 12), month.month % 12 + 1, 1)
    days = [d for d in PURCHASES[partner] if start <= d < end]
    gaps = [(b - a).days for a, b in zip(days, days[1:])]
    return Decimal(str(statistics.median(gaps))).quantize(Decimal("0.1"))


def test_customer_status(tmp_path, data_dir, test_db):
    pytest.importorskip("dbt.cli.main")
    from common.settings import data_paths
    from loader.load import run as load

    def rows(sql: str, *params) -> list[dict]:
        cur = test_db.execute(sql, params)
        names = [c.name for c in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]

    def period(day: date) -> dict[str, dict]:
        return {r["partner_code"]: r for r in rows(
            "select * from mart.fact_customer_status_month where period_end = %s", day)}

    def calendar(*days: date) -> dict[date, tuple]:
        return {r["date_day"]: (r["year_offset"], r["month_offset"], r["is_ytd"], r["is_last_12_months"])
                for r in rows("select * from mart.dim_date where date_day = any(%s)", list(days))}

    def build_up_to(last_day: date, first_day: date) -> None:
        _exports(paths.inbox, (first_day, last_day))
        for source in ("vegszamlak", "vegszamla_sorok"):
            assert load(source, test_db, paths, echo=False).loaded == 1
        success, run_id = run_dbt(test_db, "build", "--exclude", "anomaly_source_freshness")
        assert success
        not_passed = {uid.split(".")[2] for (uid,) in test_db.execute(
            "select unique_id from meta.dbt_result where run_id = %s and status not in ('success', 'pass')", (run_id,))}
        assert not {"customer_status_reconciles", "window_start_known_days"} & not_passed

    paths = data_paths().ensure()

    # 1. the files up to 30 Sep: the reference day is a month end, the newest row the closed September
    build_up_to(MONTH_END, date(2023, 1, 1))
    assert calendar(MONTH_END, date(2026, 10, 1), date(2025, 10, 1), date(2025, 9, 30)) == {
        MONTH_END: (0, 0, True, True),
        date(2026, 10, 1): (0, 1, False, False),            # the next month: +1
        date(2025, 10, 1): (-1, -11, False, True),          # the 12 calendar months Oct 2025 – Sep 2026
        date(2025, 9, 30): (-1, -12, True, False)}
    assert rows("select max(period_end) as newest from mart.fact_customer_status_month") == [{"newest": MONTH_END}]
    september = rows("select * from mart.fact_customer_status_month where period_end = %s order by partner_code",
                     MONTH_END)

    # 2. the October file up to 19 Oct: the reference day mid-month
    build_up_to(KNOWN_UNTIL, date(2026, 10, 1))
    revenue = rows("select revenue_huf from core.invoice where invoice_number = 'VSz-2025/00001'")[0]["revenue_huf"]

    # the relative columns of dim_date count to the reference day, to the day
    assert calendar(KNOWN_UNTIL, date(2026, 10, 20), date(2025, 10, 19), date(2025, 10, 20),
                    date(2026, 1, 1), date(2024, 2, 29)) == {
        KNOWN_UNTIL: (0, 0, True, True),
        date(2026, 10, 20): (0, 0, False, False),           # after the reference day
        date(2025, 10, 19): (-1, -12, True, False),         # a year earlier: the same part of last year,
        date(2025, 10, 20): (-1, -12, False, True),         # but the window starts the day after
        date(2026, 1, 1): (0, -9, True, True),
        date(2024, 2, 29): (-2, -32, True, False)}          # Feb 29 counts as Feb 28

    # the rows: the month ends from two windows after the first purchase month, then the reference day
    assert [r["period_end"] for r in rows(
        "select distinct period_end from mart.fact_customer_status_month order by 1")] == [
        _month_end(2025 + (m >= 12), m % 12 + 1) for m in range(21)] + [KNOWN_UNTIL]
    assert rows("select count(*) as n from mart.fact_customer_status_month where customer_key is null") == [{"n": 0}]

    # a closed month does not change when the next file arrives
    assert rows("select * from mart.fact_customer_status_month where period_end = %s order by partner_code",
                MONTH_END) == september

    sep = period(MONTH_END)
    assert {p: r["status"] for p, r in sep.items()} == {
        "10001": "new", "10002": "reactivated", "10003": "retained", "10004": "retained",
        "10005": "retained", "10006": "lost", "10007": "lapsed_occasional", "10008": "lost", "10009": "retained",
        "10011": "new"}

    # windows, counts and revenue
    r = sep["10003"]
    assert (r["invoice_count_12m"], r["invoice_count_prev_12m"], r["invoice_count_total"]) == (12, 12, 45)
    assert (r["revenue_12m"], r["revenue_prev_12m"], r["revenue_change"]) == (12 * revenue, 12 * revenue, 0)
    r = sep["10005"]
    current = sum(date(2025, 10, 1) <= d for d in PURCHASES["10005"])
    assert (r["invoice_count_12m"], r["invoice_count_prev_12m"]) == (current, len(PURCHASES["10005"]) - current)
    assert r["revenue_change"] == (2 * current - len(PURCHASES["10005"])) * revenue
    assert [sep[p]["invoice_count_total"] for p in ("10006", "10007", "10008")] == [3, 1, 3]

    # days since the last purchase, the rhythm and overdue
    assert sep["10003"]["days_since_last_invoice"] == 15
    assert sep["10003"]["usual_gap_days"] == _usual_gap("10003", date(2026, 9, 1))
    assert sep["10005"]["days_since_last_invoice"] == (MONTH_END - PURCHASES["10005"][-1]).days
    assert sep["10005"]["usual_gap_days"] == Decimal("14.0") and sep["10005"]["is_overdue"] is True
    assert sep["10003"]["is_overdue"] is False and sep["10004"]["is_overdue"] is False
    assert sep["10001"]["usual_gap_days"] is None and sep["10001"]["is_overdue"] is None   # two purchase days
    assert [sep[p]["is_overdue"] for p in ("10006", "10007", "10008")] == [None, None, None]
    assert rows("""select count(*) as n from mart.fact_customer_status_month
                   where partner_code = '10004' and is_overdue""") == [{"n": 0}]
    overdue = {r["period_end"]: r["is_overdue"] for r in rows(
        "select period_end, is_overdue from mart.fact_customer_status_month where partner_code = '10005'")}
    assert [overdue[_month_end(2026, m)] for m in (6, 7, 8)] == [False, False, True]   # silent 1, 32, 63 days

    # the twelve-month edge, coming back, and dropping out
    assert period(_month_end(2026, 8))["10008"]["status"] == "retained"
    statuses = {r["period_end"]: r["status"] for r in rows(
        "select period_end, status from mart.fact_customer_status_month where partner_code = '10002'")}
    assert statuses == {**{_month_end(2025, m): "lapsed_occasional" for m in range(1, 8)},
                        **{_month_end(2026, m): "reactivated" for m in range(2, 10)}, KNOWN_UNTIL: "reactivated"}
    assert [r["period_end"] for r in rows(
        "select period_end from mart.fact_customer_status_month where partner_code = '10010'")] == [
        _month_end(2025, 1)]
    assert rows("select count(*) as n from mart.fact_customer_status_month where partner_code = '00003'") == [
        {"n": 0}]

    # the newest row counts to the reference day, to the day: 10011's purchase of 25 Oct 2025 is in
    # its window (20 Oct 2025 – 19 Oct 2026), so it is new, not lapsed_occasional
    newest = period(KNOWN_UNTIL)
    assert newest["10003"]["days_since_last_invoice"] == 4
    assert {p for p, r in newest.items() if r["status"] == "new"} == {"10001", "10011", "01001", "02002", "05555"}
    assert (newest["10011"]["invoice_count_12m"], newest["10011"]["invoice_count_prev_12m"]) == (1, 0)
    # 10009: its purchase of 25 Oct 2024 is in the window before (from 20 Oct 2024), of 25 Oct 2025 in the window
    assert (newest["10009"]["invoice_count_12m"], newest["10009"]["invoice_count_prev_12m"]) == (11, 10)
    window = [d for days in PURCHASES.values() for d in days if date(2025, 10, 20) <= d <= KNOWN_UNTIL]
    copies = rows("""select sum(invoice_count_12m) as n, sum(revenue_12m) as revenue from mart.fact_customer_status_month
                     where period_end = %s and partner_code like '1%%'""", KNOWN_UNTIL)[0]
    assert (copies["n"], copies["revenue"]) == (len(window), len(window) * revenue)

    # growth (dashboard 3.3): retained customers only; exactly the band (10009: +10 %) is stable
    assert {p: r["growth_class"] for p, r in sep.items()} == {
        "10001": None, "10002": None, "10003": "stable", "10004": "stable", "10005": "growing",
        "10006": None, "10007": None, "10008": None, "10009": "stable", "10011": None}
    assert (sep["10009"]["invoice_count_12m"], sep["10009"]["invoice_count_prev_12m"]) == (11, 10)
    assert period(_month_end(2026, 8))["10008"]["growth_class"] == "declining"
    assert run_dbt(test_db, "run", "--select", "fact_customer_status_month", settings={"growth_stable_band": 0.09})[0]
    assert period(MONTH_END)["10009"]["growth_class"] == "growing"

    # the reconciliation stops the build when a customer goes missing
    test_db.execute("delete from mart.fact_customer_status_month where partner_code = '10003' and period_end = %s",
                    (MONTH_END,))
    success, run_id = run_dbt(test_db, "test", "--select", "customer_status_reconciles")
    assert not success
    sample = test_db.execute("select sample from meta.dbt_result where run_id = %s", (run_id,)).fetchone()[0]
    assert [str(r["period_end"]) for r in sample] == [str(MONTH_END)]
