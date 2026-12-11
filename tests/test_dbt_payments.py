"""dbt on payments (slice 4), against Postgres: needs BI_TEST_DSN (see test_db in tests/conftest.py).

Scenario: the invoices of tests/invoice_samples.py with three changes for the payment timing rules
(VSzD-2026/00102 paid by "Előre utalás - Kiegyenlítve" with an 8-day term; Exp-2026/00107's
fulfilment moved back a day, its due date left on the issue day; VSz-2026/00108, a copy of 00101),
and two payment exports by matching time, anonymised as in the university phase:

  1 Jan 2022 –     VSzE-2022/00011  an advance invoice matched in 2022: Pontozás ideje has the day only
  25 Oct 2026      VSzE-2024/00007  an old advance invoice, matched by the 2026-09-01 cleanup
                   VSzE-2026/00042  the advance invoice deducted on VSzD-2026/00103 (matched 9:12)
                   VSz-2026/00101   10 000 Ft of it paid on 20 Oct
                   VSzD-2026/00102  paid on 14 Oct; 500 Ft exchange difference not booked
                   VSz-2026/00104/5 the storno pair, matched against each other on 16 Oct
                   Exp-2026/00107   paid on its fulfilment day; 321 Ft exchange gain not booked
                   VSz-2026/00108   paid on its fulfilment day although on credit
  15 Oct – 20 Nov  VSz-2026/00101   the rest paid on 18 Nov (6 days late)
                   VSzD-2026/00102  the exchange difference booked by hand on 5 Nov
                   Exp-2026/00107, VSz-2026/00104/5 again, unchanged (the periods overlap)
VGy-2026/00106 is never paid.
"""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo
from decimal import Decimal

import pytest

from tests.conftest import run_dbt
from tests.invoice_samples import HEADER_COLUMNS, LINE_COLUMNS, invoice_rows, write_invoice_exports
from tests.payment_samples import COLUMNS, invoice_facts, payment_state, write_payment_export
from tests.test_dbt_invoices import _load_and_build

FIRST, SECOND = (date(2022, 1, 1), date(2026, 10, 25)), (date(2026, 10, 15), date(2026, 11, 20))


def _invoices() -> tuple[list[list], list[list]]:
    """The sample invoices with the timing cases (see the module docstring)."""
    headers, lines = invoice_rows()
    col = {name: HEADER_COLUMNS.index(name) for name in HEADER_COLUMNS}
    number, line_number = col["Bizonylatszám"], LINE_COLUMNS.index("Bizonylatszám")
    for h in headers:
        if h[number] == "VSzD-2026/00102":
            h[col["Fizetési mód"]], h[col["Esedékes"]] = "előre utalás - kiegyenlítve", "2026.10.22."
        if h[number] == "Exp-2026/00107":
            h[col["Teljesítés"]] = "2026.10.16."
    copy = next(list(h) for h in headers if h[number] == "VSz-2026/00101")
    copy[number] = "VSz-2026/00108"
    headers.append(copy)
    lines += [["VSz-2026/00108", *line[1:]] for line in lines if line[line_number] == "VSz-2026/00101"]
    return headers, lines


def _payments(folder, headers) -> list:
    facts = invoice_facts(headers)

    def row(number, *args, **kwargs):
        return payment_state(facts[number], number, *args, **kwargs)

    storno_pair = [row("VSz-2026/00104", "2026.10.16. 14:00:00", "2026.10.16."),
                   row("VSz-2026/00105", "2026.10.16. 14:00:00", "2026.10.16.", kind="Vevői sztornó számla")]
    export_107 = row("Exp-2026/00107", "2026.10.17. 8:05:00", "2026.10.16.", fx_open_huf=Decimal(-321))
    first = write_payment_export(folder, FIRST, [
        row("VSzE-2022/00011", "2022.03.04.", "2022.03.04."),                # before 2023: no time
        row("VSzE-2024/00007", "2026.09.01. 15:03:05", "2026.09.01."),
        row("VSzE-2026/00042", "2026.10.13. 9:12:00", "2026.10.09."),
        row("VSz-2026/00101", "2026.10.21. 10:00:00", "2026.10.20.", paid=Decimal(10000)),
        row("VSzD-2026/00102", "2026.10.15. 11:30:00", "2026.10.14.", fx_open_huf=Decimal(500)),
        *storno_pair, export_107,
        row("VSz-2026/00108", "2026.10.14. 10:00:00", "2026.10.13."),
    ])
    second = write_payment_export(folder, SECOND, [
        row("VSz-2026/00101", "2026.11.19. 10:30:00", "2026.11.18."),
        row("VSzD-2026/00102", "2026.11.05. 16:00:00", "2026.11.05."),     # by hand: the booking day
        *storno_pair, export_107,
    ])
    return [first, second]


def test_payments_build(real_file, tmp_path, pseudo, data_dir, test_db):
    pytest.importorskip("dbt.cli.main")
    conn = test_db
    headers, lines = _invoices()
    facts = invoice_facts(headers)
    not_ok = _load_and_build(real_file, pseudo, conn,
                             [write_invoice_exports(tmp_path / "a", header_rows=headers, line_rows=lines)],
                             payments=_payments(tmp_path / "p", headers))
    assert set(not_ok) == {"invoice_partners_known"}     # Exp-2026/00107's partner (see test_dbt_invoices)

    def fake(number: str) -> str:
        return pseudo.document_number(number, whole=True)

    def anon(number: str, value: Decimal) -> Decimal:
        return Decimal(pseudo.amount(str(value), facts[number]["partner"]))

    def rows(sql: str) -> list[dict]:
        cur = conn.execute(sql)
        return [dict(zip([c.name for c in cur.description], r)) for r in cur.fetchall()]

    by_fake = {r["invoice_number"]: r for r in rows("select * from mart.fact_invoice")}
    inv = {number: by_fake[fake(number)] for number in facts if fake(number) in by_fake}

    def pick(number: str, *columns: str) -> tuple:
        return tuple(inv[number][c] for c in columns)

    # timing: Előre utalás is always in advance; a transfer due on its issue day too
    assert {n: inv[n]["payment_timing"] for n in ("VSzD-2026/00102", "Exp-2026/00107", "VSz-2026/00108")} == {
        "VSzD-2026/00102": "in_advance", "Exp-2026/00107": "in_advance", "VSz-2026/00108": "on_credit"}
    assert {r["payments_known_until"] for r in inv.values()} == {date(2026, 11, 20)}

    # paid late in two parts: the paid date is the second payment's, 6 days after the due date
    total_101 = anon("VSz-2026/00101", facts["VSz-2026/00101"]["total"])
    assert pick("VSz-2026/00101", "payment_status", "paid_amount", "open_amount", "paid_date",
                "counts_for_lateness", "days_late", "days_past_due") == (
        "paid", total_101, 0, date(2026, 11, 18), True, 6, None)
    # never paid: open in full, overdue by the days from its due date to the last day payments are known
    assert pick("VGy-2026/00106", "payment_status", "paid_amount", "open_amount", "paid_date",
                "counts_for_lateness", "days_late", "days_past_due") == (
        "unpaid", 0, anon("VGy-2026/00106", facts["VGy-2026/00106"]["total"]), None, True, None, 4)
    # an exchange difference booked later by hand moves neither the paid date nor anything paid
    assert pick("VSzD-2026/00102", "payment_status", "paid_date", "lateness_exclusion", "fx_residue_huf") == (
        "paid", date(2026, 10, 14), "not_on_credit", 0)
    # an exchange gain not booked: paid, and the residue is listed (negative), not open
    status, open_, residue = pick("Exp-2026/00107", "payment_status", "open_amount", "fx_residue_huf")
    assert status == "paid" and open_ == 0 and residue < 0
    # settled by its advance invoice: paid on the advance invoice's payment day
    assert pick("VSzD-2026/00103", "payment_status", "paid_amount", "open_amount", "paid_date") == (
        "paid", 0, 0, date(2026, 10, 9))
    # out of the lateness measures, each for its reason
    assert {n: inv[n]["lateness_exclusion"] for n in ("VSz-2026/00104", "VSz-2026/00105", "VSz-2026/00108")} == {
        "VSz-2026/00104": "storno", "VSz-2026/00105": "storno", "VSz-2026/00108": "paid_by_fulfilment"}

    # the payments: one per change of the paid amount; the overlapping, unchanged rows not again
    payments = {}
    for r in rows("select * from mart.fact_payment order by paid_on"):
        payments.setdefault(r["invoice_number"], []).append(r)
    pay = {number: payments[fake(number)] for number in facts if fake(number) in payments}
    assert {n: [p["paid_on"] for p in ps] for n, ps in pay.items()} == {
        "VSzE-2022/00011": [date(2022, 3, 4)], "VSzE-2024/00007": [date(2026, 9, 1)],
        "VSzE-2026/00042": [date(2026, 10, 9)],
        "VSz-2026/00101": [date(2026, 10, 20), date(2026, 11, 18)], "VSzD-2026/00102": [date(2026, 10, 14)],
        "VSz-2026/00104": [date(2026, 10, 16)], "VSz-2026/00105": [date(2026, 10, 16)],
        "Exp-2026/00107": [date(2026, 10, 16)], "VSz-2026/00108": [date(2026, 10, 13)]}
    assert pay["VSz-2026/00101"][0]["amount"] == total_101 - anon("VSz-2026/00101",
                                                                  facts["VSz-2026/00101"]["total"] - 10000)
    # the matching time, written with a one-digit hour, is read as Budapest time
    assert pay["VSzE-2026/00042"][0]["matched_at"] == datetime(2026, 10, 13, 9, 12, tzinfo=ZoneInfo("Europe/Budapest"))
    # before 2023 ACTUAL kept the day only: midnight Budapest time
    assert pay["VSzE-2022/00011"][0]["matched_at"] == datetime(2022, 3, 4, tzinfo=ZoneInfo("Europe/Budapest"))
    # the cleanup day of an old advance invoice is not a payment day; advance invoices are marked
    assert (pay["VSzE-2024/00007"][0]["paid_on_known"], pay["VSzE-2024/00007"][0]["is_advance_invoice"]) == (
        False, True)
    assert all(ps[0]["paid_on_known"] for n, ps in pay.items() if n != "VSzE-2024/00007")
    # a storno pair matched against each other cancels out in money received
    assert pay["VSz-2026/00104"][0]["amount_huf"] + pay["VSz-2026/00105"][0]["amount_huf"] == 0


def test_payment_warnings(real_file, tmp_path, pseudo, data_dir, test_db):
    """A payment file that disagrees with the invoices: an invoice of the loaded period missing, a
    total other than the invoice's, a balance that is not total − matched. Each warns once."""
    pytest.importorskip("dbt.cli.main")
    headers, lines = invoice_rows()
    facts = invoice_facts(headers)
    missing = dict(facts["VSz-2026/00101"])                           # issued in the loaded period
    other_total = dict(facts["VGy-2026/00106"], total=facts["VGy-2026/00106"]["total"] + 100)
    odd_balance = payment_state(facts["VSz-2026/00104"], "VSz-2026/00104", "2026.10.20. 10:00:00", "2026.10.20.",
                                paid=Decimal(1000))
    odd_balance[COLUMNS.index("Egyenleg")] = 0                        # "paid", yet only 1 000 Ft matched
    payments = write_payment_export(tmp_path / "p", (date(2026, 10, 13), date(2026, 10, 25)), [
        payment_state(missing, "VSz-2026/00199", "2026.10.20. 10:00:00", "2026.10.20."),
        payment_state(other_total, "VGy-2026/00106", "2026.10.20. 10:00:00", "2026.10.20."),
        odd_balance,
    ])
    not_ok = _load_and_build(real_file, pseudo, test_db, [write_invoice_exports(tmp_path / "a")],
                             payments=[payments])
    assert set(not_ok) == {"invoice_partners_known", "paid_invoices_loaded", "payments_match_invoices",
                           "payment_balances_match_amounts"}
    assert [r["invoice_number"] for r in not_ok["paid_invoices_loaded"]] == [
        pseudo.document_number("VSz-2026/00199", whole=True)]
    assert [r["invoice_number"] for r in not_ok["payments_match_invoices"]] == [
        pseudo.document_number("VGy-2026/00106", whole=True)]
    assert [r["invoice_number"] for r in not_ok["payment_balances_match_amounts"]] == [
        pseudo.document_number("VSz-2026/00104", whole=True)]


def test_invoices_to_settle(real_file, tmp_path, pseudo, data_dir, test_db):
    """One payment export (to 20 Nov) naming only VSzD-2026/00102 (prepaid), partly paid; every other
    invoice is open in full. With settle_after_days 3: listed are the invoices not on credit open
    more than 3 days past due (VSzD-2026/00102; Exp-2026/00107, in advance) and the storno pair never
    matched against each other (VSz-2026/00104/5). The invoices on credit are receivables, however
    late (VGy-2026/00106, VSz-2026/00101, 00108): not listed, and only they are overdue in the lookup."""
    pytest.importorskip("dbt.cli.main")
    conn = test_db
    headers, lines = _invoices()
    facts = invoice_facts(headers)
    payments = write_payment_export(tmp_path / "p", SECOND, [
        payment_state(facts["VSzD-2026/00102"], "VSzD-2026/00102", "2026.10.20. 10:00:00", "2026.10.20.",
                      paid=Decimal(1)),
    ])
    not_ok = _load_and_build(real_file, pseudo, conn,
                             [write_invoice_exports(tmp_path / "a", header_rows=headers, line_rows=lines)],
                             payments=[payments], settings={"settle_after_days": 3})
    assert set(not_ok) == {"invoice_partners_known", "invoices_to_settle"}

    def fake(number: str) -> str:
        return pseudo.document_number(number, whole=True)

    expected = {fake("VSzD-2026/00102"): ("not_on_credit_open", True),
                fake("Exp-2026/00107"): ("not_on_credit_open", False),
                fake("VSz-2026/00104"): ("storno_pair_open", False),
                fake("VSz-2026/00105"): ("storno_pair_open", False)}
    listed = conn.execute("""select t.invoice_number, t.settle_reason, t.has_payment_record,
                                    t.partner_code = f.partner_code and t.customer_key = f.customer_key
                             from mart.fact_invoice_to_settle t
                             join mart.fact_invoice f using (invoice_number)""").fetchall()
    assert {number: (reason, record) for number, reason, record, _ in listed} == expected
    assert all(same for *_, same in listed)                   # the partner and its version of fact_invoice
    assert {r["invoice_number"] for r in not_ok["invoices_to_settle"]} == set(expected)

    # receivables still age every open invoice outside the storno pair, on credit or not; the
    # lookup's overdue counts only those on credit
    aged = dict(conn.execute("select invoice_number, aging_bucket from mart.fact_invoice").fetchall())
    assert aged[fake("VSzD-2026/00102")] is not None and aged[fake("VSz-2026/00104")] is None
    overdue = dict(conn.execute("select invoice_number, counts_for_lateness and days_past_due > 0 "
                                "from lookup.customer_open_item").fetchall())
    assert overdue == {fake("VSzD-2026/00102"): False, fake("Exp-2026/00107"): False,
                       fake("VSz-2026/00101"): True, fake("VSz-2026/00108"): True,
                       fake("VGy-2026/00106"): True}
    balance = {(p, c): (n, o) for p, c, n, o in conn.execute(
        "select partner_code, currency, overdue_invoice_count, open_invoice_count from lookup.customer_balance")}
    assert balance[(pseudo.partner_code("02002"), "EUR")] == (0, 1)     # VSzD-2026/00102: open, not overdue


def test_warnings_only_for_what_can_be_acted_on(tmp_path, data_dir, test_db):
    """Files loaded as ACTUAL wrote them (no anonymiser, which accepts only ACTUAL's document numbers).
    paid_invoices_loaded looks up only numbers in ACTUAL's format: a document in another numbering is
    in no invoice export. invoice_partners_known and shipping_addresses_parsed look only at invoices
    of the last recent_invoice_days (30 in TEST_SETTINGS): an older one cannot be corrected, so its
    warning fades."""
    pytest.importorskip("dbt.cli.main")
    from common.settings import data_paths
    from loader.load import run as load

    paths = data_paths().ensure()
    headers, lines = invoice_rows()
    col = {name: HEADER_COLUMNS.index(name) for name in HEADER_COLUMNS}
    for h in headers:
        if h[col["Bizonylatszám"]] == "Exp-2026/00107":       # its partner's only invoice, two months old
            h[col["Kiállítás"]] = h[col["Teljesítés"]] = h[col["Esedékes"]] = "2026.08.03."
            h[col["Cím (hová)"]] = "Delta Trading LLC, New York"
        if h[col["Bizonylatszám"]] == "VGy-2026/00106":       # recent
            h[col["Cím (hová)"]] = "Alfa Tesztelő Kft., Kecskemét"
    write_invoice_exports(paths.inbox, period=(date(2026, 8, 1), date(2026, 10, 19)), header_rows=headers,
                          line_rows=lines)
    fact = invoice_facts(headers)["VSz-2026/00101"]
    write_payment_export(paths.inbox, (date(2026, 10, 13), date(2026, 10, 25)), [
        payment_state(fact, "VSz-2026/00199", "2026.10.20. 10:00:00", "2026.10.20."),     # ACTUAL's, not loaded
        payment_state(fact, "BQ7S-B123456", "2026.10.20. 10:00:00", "2026.10.20."),       # another numbering
    ])
    for source in ("vegszamlak", "vegszamla_sorok", "vevoi_szamlak_teljesitesei"):
        assert load(source, test_db, paths, echo=False).loaded == 1
    success, run_id = run_dbt(test_db, "build", "--exclude", "anomaly_source_freshness")
    assert success
    samples = {uid.split(".")[2]: sample for uid, sample in test_db.execute(
        "select unique_id, sample from meta.dbt_result where run_id = %s and status = 'warn'", (run_id,))}
    assert [r["invoice_number"] for r in samples["paid_invoices_loaded"]] == ["VSz-2026/00199"]
    # no partner file is loaded: every partner is a placeholder, but 05555 only on an old invoice
    assert sorted(r["partner_code"] for r in samples["invoice_partners_known"]) == ["00003", "01001", "02002"]
    assert [r["invoice_number"] for r in samples["shipping_addresses_parsed"]] == ["VGy-2026/00106"]
