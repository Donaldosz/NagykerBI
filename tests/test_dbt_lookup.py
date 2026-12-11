"""dbt on the customer lookup (lookup, lookup_margin) and the payment score, against Postgres: needs
BI_TEST_DSN (see test_db in tests/conftest.py).

Scenario: the payments scenario of test_dbt_payments.py, with two changes:
  - Alfa Tesztelő (01001) gets a third contact that is neither the default nor the finance contact;
  - its weekly collective invoice VGy-2026/00106 gets one more line, ten pricey 00.258.0 coils, so
    that item is first by revenue but last by number of invoices.
01001 then has, on credit: VSz-2026/00101 paid 6 days late, VGy-2026/00106 unpaid and 4 days past
its due date when payments are known (20 Nov), VSz-2026/00108 paid by its fulfilment day (not
judged). Exp-2026/00107's partner (05555) is a placeholder customer. No item file is loaded: every
item is a placeholder without stock data. The payment score and the lookup's windows use the
settings of TEST_SETTINGS (tests/conftest.py): grace 3 days, at least 3 invoices, 90 quiet days.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

import tests.invoice_samples as samples
from tests.conftest import check_role_access, run_dbt
from tests.invoice_samples import write_invoice_exports
from tests.payment_samples import invoice_facts
from tests.test_dbt_invoices import _load_and_build
from tests.test_dbt_payments import _invoices, _payments

EXTRA_CONTACT = (b"\t\t\t<partnercontact>\n\t\t\t\t<contact_id>9004</contact_id>\n"
                 b"\t\t\t\t<contact_name>Teszt Elek</contact_name>\n\t\t\t\t<default_contact>0</default_contact>\n"
                 b"\t\t\t\t<position>beszerzes</position>\n\t\t\t\t<street/>\n\t\t\t\t<mobil>30/111-2222</mobil>\n"
                 b"\t\t\t\t<email>elek.teszt@alfa-tesztelo.invalid</email>\n\t\t\t</partnercontact>\n")
PRICEY_LINE = ("00.258.0", "Mágnestekercs 24V DC (30mm)", 9000, 10, 25, 27, 85059000)


def build_lookup_scenario(real_file, folder, pseudo, conn, monkeypatch) -> None:
    """Load and build the scenario (the module docstring) into the empty test database; the API
    tests (tests/test_api.py) use it too."""
    text = real_file.read_bytes()
    end = b"\t\t</partnercontacts>"
    real_file.write_bytes(text.replace(end, EXTRA_CONTACT + end, 1))
    invoices = [list(i) for i in samples.INVOICES]
    for invoice in invoices:
        if invoice[0] == "VGy-2026/00106":
            invoice[-1] = [*invoice[-1], PRICEY_LINE]
    monkeypatch.setattr(samples, "INVOICES", [tuple(i) for i in invoices])
    headers, lines = _invoices()
    not_ok = _load_and_build(real_file, pseudo, conn,
                             [write_invoice_exports(folder / "a", header_rows=headers, line_rows=lines)],
                             payments=_payments(folder / "p", headers))
    assert set(not_ok) == {"invoice_partners_known"}     # the placeholder partner (see test_dbt_invoices)


@pytest.fixture
def lookup_db(real_file, tmp_path, pseudo, data_dir, test_db, monkeypatch):
    """The scenario loaded and built; yields (conn, pseudo)."""
    pytest.importorskip("dbt.cli.main")
    build_lookup_scenario(real_file, tmp_path, pseudo, test_db, monkeypatch)
    yield test_db, pseudo


def _rows(conn, sql: str, *params) -> list[dict]:
    cur = conn.execute(sql, params)
    return [dict(zip([c.name for c in cur.description], r)) for r in cur.fetchall()]


def test_lookup_customer_and_open_items(lookup_db):
    conn, pseudo = lookup_db
    alfa, placeholder = pseudo.partner_code("01001"), pseudo.partner_code("05555")

    # one row per current customer, the placeholder too; the search keys follow the SQL functions
    assert _rows(conn, "select count(*) as n from lookup.customer") == _rows(
        conn, "select count(*) as n from mart.dim_customer where is_current")
    assert _rows(conn, "select is_placeholder from lookup.customer where partner_code = %s", placeholder) == [
        {"is_placeholder": True}]
    assert _rows(conn, """select count(*) as n from lookup.customer
                          where name_key is distinct from lookup.name_key(customer_name)""") == [{"n": 0}]
    assert _rows(conn, "select lookup.name_key('Bíró  LEVENTE') = lookup.name_key('biro levente') as same") == [
        {"same": True}]
    assert _rows(conn, "select lookup.code_key('PU 6,35/4,35N') as a, lookup.code_key('pu6.35-4.35n') as b") == [
        {"a": "pu635435n", "b": "pu635435n"}]
    row = _rows(conn, "select * from lookup.customer where partner_code = %s", alfa)[0]
    assert row["vat_key"] and row["vat_key"].isdigit()
    # the term of the newest invoice on credit (VGy-2026/00106: 30 days); revenue over the window
    assert row["payment_term_days"] == 30
    assert row["revenue_recent_huf"] == _rows(
        conn, "select sum(revenue_huf) as s from mart.fact_invoice where partner_code = %s", alfa)[0]["s"]
    assert row["revenue_previous_huf"] == 0

    # only the default and the finance contact (core has the third one too)
    assert sorted(r["contact_id"] for r in _rows(
        conn, "select contact_id from core.partner_contact where partner_code = %s", alfa)) == [9001, 9002, 9004]
    assert _rows(conn, """select contact_id, is_default, is_finance_contact from lookup.customer_contact
                          where partner_code = %s order by 1""", alfa) == [
        {"contact_id": 9001, "is_default": False, "is_finance_contact": True},
        {"contact_id": 9002, "is_default": True, "is_finance_contact": False}]

    # no cost or margin column anywhere in lookup; every reader reads its own schemas only
    assert _rows(conn, """select table_name, column_name from information_schema.columns
                          where table_schema = 'lookup' and (column_name like '%%cost%%'
                                                             or column_name like '%%margin%%')""") == []
    check_role_access(conn)

    open_number = pseudo.document_number("VGy-2026/00106", whole=True)
    # only VGy-2026/00106 is open: 4 days past due on 20 Nov, band 1_30 with the seed's label and order;
    # paid and storno invoices have none
    band = _rows(conn, """select aging_bucket_name, sort_order as aging_bucket_order from core.aging_bucket
                          where aging_bucket = '1_30'""")[0]
    assert _rows(conn, """select invoice_number, days_past_due, aging_bucket, aging_bucket_name, aging_bucket_order
                          from mart.fact_invoice where aging_bucket is not null""") == [
        {"invoice_number": open_number, "days_past_due": 4, "aging_bucket": "1_30", **band}]
    gross = _rows(conn, "select gross from mart.fact_invoice where invoice_number = %s", open_number)[0]["gross"]
    assert _rows(conn, "select invoice_number, open_amount from lookup.customer_open_item") == [
        {"invoice_number": open_number, "open_amount": gross}]
    assert _rows(conn, "select * from lookup.customer_balance") == [
        {"partner_code": alfa, "currency": "HUF", "open_amount": gross, "overdue_amount": gross,
         "open_invoice_count": 1, "overdue_invoice_count": 1, "max_days_overdue": 4}]


def test_payment_score_and_top_items(lookup_db):
    conn, pseudo = lookup_db
    alfa = pseudo.partner_code("01001")
    rating_name = {r["payment_rating"]: r["payment_rating_name"] for r in _rows(
        conn, "select payment_rating, payment_rating_name from core.payment_rating")}

    def score(**settings) -> dict:
        if settings:
            success, _ = run_dbt(conn, "run", "--select", "fact_customer_payment_score", settings=settings)
            assert success
        return _rows(conn, """select on_time_count, late_paid_count, overdue_open_count, judged_invoice_count,
                                     on_time_share, avg_days_late, payment_rating, payment_rating_name
                              from mart.fact_customer_payment_score where partner_code = %s""", alfa)[0]

    # grace 3: 00101 paid 6 days late and 00106 open 4 days past due are judged; two are too few
    assert score() == {"on_time_count": 0, "late_paid_count": 1, "overdue_open_count": 1, "judged_invoice_count": 2,
                       "on_time_share": Decimal("0.000"), "avg_days_late": Decimal("6.0"),
                       "payment_rating": "too_few", "payment_rating_name": rating_name["too_few"]}
    assert _rows(conn, "select payment_rating from lookup.customer where partner_code = %s", alfa) == [
        {"payment_rating": "too_few"}]
    # enough with one: none of two on time → late
    assert score(payment_score_min_invoices=1)["payment_rating"] == "late"
    # grace 4: 00106 is within it (not judged yet), 00101 still late
    assert score(payment_score_min_invoices=1, payment_grace_days=4) == {
        "on_time_count": 0, "late_paid_count": 1, "overdue_open_count": 0, "judged_invoice_count": 1,
        "on_time_share": Decimal("0.000"), "avg_days_late": Decimal("6.0"),
        "payment_rating": "late", "payment_rating_name": rating_name["late"]}
    # grace 6: 00101 is on time
    assert score(payment_score_min_invoices=1, payment_grace_days=6)["payment_rating"] == "reliable"
    # a customer without invoices on credit: nothing judged
    assert _rows(conn, """select judged_invoice_count, on_time_share, payment_rating
                          from mart.fact_customer_payment_score where partner_code = %s""",
                 pseudo.partner_code("05555")) == [
        {"judged_invoice_count": 0, "on_time_share": None, "payment_rating": "too_few"}]

    code = {real: pseudo.item_code(real) for real in ("VSR 1/4", "431 MLL", "GLS_szallitas", "00.258.0")}

    def top() -> dict:
        return {r["item_code"]: (r["rank_by_invoices"], r["rank_by_revenue"], r["invoice_count"]) for r in _rows(
            conn, "select * from lookup.customer_top_item where partner_code = %s", alfa)}

    # by invoices: VSR 1/4 and 431 MLL on three (00101, 00106, 00108), the shipping on two, the coils on
    # one; by revenue the coils lead. The storno pair (another customer) is left out.
    assert top() == {code["VSR 1/4"]: (1, 2, 3), code["431 MLL"]: (2, 3, 3),
                     code["GLS_szallitas"]: (3, 4, 2), code["00.258.0"]: (4, 1, 1)}
    # with the first one only, both leaders are kept, each with the other rank empty
    assert run_dbt(conn, "run", "--select", "lookup_customer_top_item", settings={"lookup_top_items": 1})[0]
    assert top() == {code["VSR 1/4"]: (1, None, 3), code["00.258.0"]: (None, 1, 1)}
    # what they last paid per unit: the newest line's net ÷ quantity
    last = _rows(conn, """select l.net / l.quantity as unit_price from mart.fact_invoice_line l
                          where l.partner_code = %s and l.item_code = %s""", alfa, code["00.258.0"])[0]
    assert _rows(conn, """select last_net_unit_price from lookup.customer_top_item
                          where partner_code = %s and item_code = %s""", alfa, code["00.258.0"]) == [
        {"last_net_unit_price": last["unit_price"]}]

    # items: no item file, so the six codes on the invoices (the advance too) are placeholders without
    # stock data (not 0)
    assert _rows(conn, """select count(*) as n, count(*) filter (where is_placeholder and not is_stock_tracked
                                                                 and stock_qty is null) as untracked
                          from lookup.item""") == [{"n": 6, "untracked": 6}]
    assert _rows(conn, "select count(*) as n from lookup.item where code_key is distinct from lookup.code_key(item_code)"
                 ) == [{"n": 0}]

    # freshness: every loaded source, with the age its seed row allows
    limit = {r["source_id"]: r["max_age_days"] for r in _rows(conn, "select * from core.source_freshness")}
    assert {r["source_id"]: r["max_age_days"] for r in _rows(conn, "select * from lookup.freshness")} == {
        source: limit[source] for source in
        ("partner_export", "vegszamlak", "vegszamla_sorok", "vevoi_szamlak_teljesitesei")}


def _spring_invoice(number: str, issue: str, lines: list[tuple]) -> tuple:
    """A copy of Alfa's VSz-2026/00101 (01001) with another number, day and lines."""
    invoice = list(samples.INVOICES[0])
    invoice[0], invoice[5], invoice[6], invoice[-1] = number, issue, issue, lines
    return tuple(invoice)


PLUG = ("00.349.0", "Csatlakozó dugó 24V LED (30mm)", 2650, 5, 0, 27, 85369010)
COIL = ("00.258.0", "Mágnestekercs 24V DC (30mm)", 3990, 2, 0, 27, 85059000)
VALVE = ("VSR 1/4", 'Gyorsleürítő, 1/4"', 1234, 2, 0, 27, 84812090)


def test_lapsed_items_and_months(real_file, tmp_path, pseudo, data_dir, test_db, monkeypatch):
    """Alfa bought in spring: the plug on three invoices, the coil on two, the valve on one (it buys
    the valve in October again). Only the plug is lapsed: on enough invoices, none in the 90 days
    before the newest invoice (17 Oct). The revenue chart has Alfa's spring and October months."""
    pytest.importorskip("dbt.cli.main")
    spring = [_spring_invoice("VSz-2026/00051", "2026.05.04.", [PLUG, COIL]),
              _spring_invoice("VSz-2026/00052", "2026.05.25.", [PLUG, VALVE]),
              _spring_invoice("VSz-2026/00053", "2026.06.15.", [PLUG, COIL])]
    monkeypatch.setattr(samples, "INVOICES", [*spring, *samples.INVOICES])
    not_ok = _load_and_build(real_file, pseudo, test_db, [write_invoice_exports(
        tmp_path / "a", period=(date(2026, 5, 1), date(2026, 10, 19)))])
    assert set(not_ok) == {"invoice_partners_known"}
    alfa = pseudo.partner_code("01001")
    assert _rows(test_db, """select partner_code, item_code, previous_invoice_count from lookup.customer_lapsed_item""") == [
        {"partner_code": alfa, "item_code": pseudo.item_code("00.349.0"), "previous_invoice_count": 3}]
    months = _rows(test_db, """select month, revenue_huf > 0 as sold, is_partial from lookup.customer_month
                               where partner_code = %s order by month""", alfa)
    assert len(months) == 24 and months[-1] == {"month": date(2026, 10, 1), "sold": True, "is_partial": True}
    assert [m["month"] for m in months if m["sold"]] == [date(2026, 5, 1), date(2026, 6, 1), date(2026, 10, 1)]
