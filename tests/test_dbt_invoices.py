"""dbt on invoices (slice 2), against Postgres: needs BI_TEST_DSN (see test_db in tests/conftest.py).

Scenario: the invented partner fixture and the invented invoices of tests/invoice_samples.py, both
anonymised as in the university phase, so partner codes and invoice numbers are pseudonymised and
the joins between the sources must still hold. Two overlapping invoice periods:
  13–19 Oct  all seven invoices
  16–22 Oct  the invoices issued from the 16th again; VGy-2026/00106 now paid (Fizetve: Igen)
Exp-2026/00107's partner (05555) is not in the partner fixture: it becomes a placeholder customer,
the build's only warning. No item file is loaded, so every item is a placeholder and every line but
the advance is goods (also the shipping item, which has no cost): the margin covers the goods with
a cost, by the weighted average or the last purchase price; the storno takes its original's cost.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from anonymiser.anonymise import anonymise_file
from common.settings import data_paths
from tests.conftest import check_role_access, run_dbt, seed_rows, set_seed_rows
from tests.invoice_samples import COSTS, HEADER_COLUMNS, INVOICES, LINE_COLUMNS, invoice_rows, write_invoice_exports

TIMING = {   # the approved rules, per invented invoice (see core/invoice.sql)
    "VSz-2026/00101": "on_credit",      # transfer, 30 days
    "VSzD-2026/00102": "in_advance",    # online card
    "VSzD-2026/00103": "in_advance",    # settled by an advance invoice
    "VSz-2026/00104": "on_credit",
    "VSz-2026/00105": "on_credit",
    "VGy-2026/00106": "on_credit",
    "Exp-2026/00107": "in_advance",     # transfer with a 0-day term
}
SECOND_PERIOD = (date(2026, 10, 16), date(2026, 10, 22))


def _second_period_files(folder):
    """The invoices issued from the 16th, exported again: VGy-2026/00106 is paid by now."""
    headers, lines = invoice_rows()
    later = {n for n, _, _, _, _, issue, *_ in INVOICES if issue >= "2026.10.16."}
    number, paid, line_number = (HEADER_COLUMNS.index("Bizonylatszám"), HEADER_COLUMNS.index("Fizetve"),
                                 LINE_COLUMNS.index("Bizonylatszám"))
    headers = [list(h) for h in headers if h[number] in later]
    for h in headers:
        if h[number] == "VGy-2026/00106":
            h[paid] = "Igen"
    return write_invoice_exports(folder, period=SECOND_PERIOD, header_rows=headers,
                                 line_rows=[l for l in lines if l[line_number] in later])


def _load_and_build(real_file, pseudo, conn, exports, payments=(), seeds=None,
                    settings=None) -> dict[str, list[dict]]:
    """Anonymise the partner fixture, the invoice exports and the payment exports, load them, build
    (with the test's own seeds and settings, see run_dbt): the tests that did not pass, by name,
    with the rows each returned."""
    from loader.load import run as load

    paths = data_paths()
    anonymise_file("partner_export", real_file, paths.inbox, paths.reports, pseudo, full=True)
    for header, lines in exports:
        anonymise_file("vegszamlak", header, paths.inbox, paths.reports, pseudo)
        anonymise_file("vegszamla_sorok", lines, paths.inbox, paths.reports, pseudo)
    for payment_file in payments:
        anonymise_file("vevoi_szamlak_teljesitesei", payment_file, paths.inbox, paths.reports, pseudo)
    for source in ("partner_export", "vegszamlak", "vegszamla_sorok", "vevoi_szamlak_teljesitesei"):
        load(source, conn, paths, echo=False)
    success, run_id = run_dbt(conn, "build", "--exclude", "anomaly_source_freshness",    # tested in test_dbt_products
                              seeds=seeds, settings=settings)
    assert success
    return {uid.split(".")[2]: sample for uid, sample in conn.execute(
        "select unique_id, sample from meta.dbt_result where run_id = %s and status not in ('success', 'pass')",
        (run_id,)).fetchall()}


def test_invoices_build(real_file, tmp_path, pseudo, data_dir, test_db):
    pytest.importorskip("dbt.cli.main")
    conn = test_db
    not_ok = _load_and_build(real_file, pseudo, conn,
                             [write_invoice_exports(tmp_path / "a"), _second_period_files(tmp_path / "b")])
    assert set(not_ok) == {"invoice_partners_known"}

    def q(sql: str, *params):
        return conn.execute(sql, params).fetchall()

    def fake(number: str) -> str:
        return pseudo.document_number(number, whole=True)

    # each invoice once, from its newest file
    assert q("select count(*), count(distinct invoice_number) from core.invoice") == [(7, 7)]
    assert q("select paid_at_export from core.invoice where invoice_number = %s", fake("VGy-2026/00106")) == [(True,)]
    assert q("select count(*) from core.invoice_line") == [(len(invoice_rows()[1]),)]

    facts = {r[0]: r[1:] for r in q("""select invoice_number, payment_timing, net_huf, revenue_huf,
                                              advance_deducted_huf, is_storno, is_cancelled,
                                              cancelled_by_invoice_number, original_invoice_number,
                                              is_collective, customer_key
                                       from mart.fact_invoice""")}
    assert {number: facts[fake(number)][0] for number in TIMING} == TIMING

    # an advance-settled invoice: total 0, revenue from its item lines, the advance equal to it
    _, net_huf, revenue, advance, *_ = facts[fake("VSzD-2026/00103")]
    assert net_huf == 0 and revenue > 0 and advance == revenue

    # a storno pair: linked both ways, and it adds up to 0
    original, storno = facts[fake("VSz-2026/00104")], facts[fake("VSz-2026/00105")]
    assert original[5] and original[6] == fake("VSz-2026/00105")
    assert storno[4] and storno[7] == fake("VSz-2026/00104")
    assert original[2] + storno[2] == 0
    assert facts[fake("VGy-2026/00106")][8] is True

    # every invoice has a customer; the unknown partner is a placeholder
    assert all(f[9] for f in facts.values())
    assert q("select partner_code, customer_key from mart.dim_customer where is_placeholder") == [
        (pseudo.partner_code("05555"), facts[fake("Exp-2026/00107")][9])]

    # the lines add up to each invoice's revenue after one rounding
    assert q("""select count(*) from mart.fact_invoice f
                join (select invoice_number, sum(net_huf) as items from mart.fact_invoice_line
                      where line_type <> 'advance_deduction' group by 1) l using (invoice_number)
                where round(l.items) <> f.revenue_huf""") == [(0,)]
    assert q("""select count(*) from mart.fact_invoice_line
                where line_type = 'advance_deduction' and item_code = 'Előleg'""") == [(1,)]

    # the keys are declared in the database (Metabase reads them)
    assert set(q("""select table_name, count(*) from information_schema.table_constraints
                    where table_schema = 'mart' and constraint_type = 'FOREIGN KEY' group by 1""")) == {
        ("fact_invoice", 5), ("fact_invoice_line", 4), ("fact_product_price", 1), ("bridge_product_link", 2),
        ("fact_payment", 2), ("fact_stock_current", 1), ("fact_revenue_pacing", 1),
        ("fact_customer_payment_score", 1), ("fact_customer_status_month", 2),
        ("fact_customer_concentration_annual", 1), ("fact_invoice_to_settle", 2)}
    assert q("select ship_country, ship_city from mart.fact_invoice where invoice_number = %s",
             fake("VSzD-2026/00102")) == [("DE", "Jülich")]
    assert q("select revenue_net from mart.fact_invoice where invoice_number = %s",
             fake("Exp-2026/00107"))[0][0] == round(Decimal(q(
                 "select sum(net) from core.invoice_line where invoice_number = %s", fake("Exp-2026/00107"))[0][0]), 2)

    # the delivery note of each line (one per line on the weekly collective invoice); the internal note
    notes = [r[0] for r in q("select delivery_note_number from mart.fact_invoice_line where invoice_number = %s",
                             fake("VGy-2026/00106"))]
    assert len(set(notes)) == 2 and all(n.startswith("VSl-2026/") for n in notes)
    assert q("select count(*) from core.invoice where internal_note is not null") == [(2,)]

    # the margin: every revenue line once (all but the advance); only goods with a cost are in it
    margin = q("""select invoice_number, line_no, item_code, in_margin, cost_source, cost_from_original, quantity,
                         net_huf, unit_cost_huf, margin_huf, unit_cost_last_purchase_huf, margin_last_purchase_huf
                  from mart_margin.fact_margin_line""")
    assert len(margin) == len(invoice_rows()[1]) - 1
    source = {}
    for _, _, item, in_margin, cost_source, _, qty, net, unit, gain, unit_last, gain_last in margin:
        source.setdefault(item, set()).add(cost_source)
        assert in_margin == (cost_source != "none") == (gain is not None)
        if in_margin:
            assert (gain, gain_last) == (net - unit * qty, net - unit_last * qty)
    code = {real: pseudo.item_code(real) for real in ("VSR 1/4", "431 MLL", "00.258.0", "00.349.0", "GLS_szallitas")}
    assert {real: source[fake_code] for real, fake_code in code.items()} == {
        "VSR 1/4": {"weighted_avg"}, "00.258.0": {"weighted_avg"},
        "431 MLL": {"last_purchase"},                       # no average cost: the last purchase price
        "00.349.0": {"none"}, "GLS_szallitas": {"none"}}    # no cost at all: revenue, not margin

    def anonymised(real_item: str, value: Decimal) -> Decimal:
        factor = pseudo.cost_factor(real_item) / pseudo.quantity_factor(real_item)
        return Decimal(pseudo.scaled(str(value), factor))

    last, average = COSTS["VSR 1/4"]
    assert {(r[8], r[10]) for r in margin if r[2] == code["VSR 1/4"]} == {
        (anonymised("VSR 1/4", average), anonymised("VSR 1/4", last))}
    # the storno line takes the original line's cost: the cancelled pair's margin is exactly 0
    pair = {r[0]: r for r in margin if r[0] in (fake("VSz-2026/00104"), fake("VSz-2026/00105"))}
    original, storno = pair[fake("VSz-2026/00104")], pair[fake("VSz-2026/00105")]
    assert storno[5] and not original[5] and storno[8] == original[8] == anonymised("431 MLL", COSTS["431 MLL"][0])
    assert original[9] + storno[9] == 0 and original[11] + storno[11] == 0

    # the margin is read only through metabase_margin and lookup_api_margin (and every reader reads its schemas)
    check_role_access(conn)


def test_margin_warnings(real_file, tmp_path, pseudo, data_dir, test_db):
    """A line file in another column layout (no cost columns) and a storno whose line number differs
    from its original's: both warn, with the file and the storno line; the margin stays consistent.
    The renumbered storno has a line 2 without a line 1: a hole in its numbering, which warns too."""
    pytest.importorskip("dbt.cli.main")
    headers, lines = invoice_rows()
    number, line_no = LINE_COLUMNS.index("Bizonylatszám"), LINE_COLUMNS.index("S.sz.")
    for line in lines:
        if line[number] == "VSz-2026/00105":
            line[line_no] = 2                                       # renumbered: matches no original line
    columns = [c for c in LINE_COLUMNS if c not in ("Utolsó besz.ár", "Mérlegelt átlagár")]
    conn = test_db
    not_ok = _load_and_build(real_file, pseudo, conn, [write_invoice_exports(
        tmp_path / "a", header_rows=headers, line_rows=lines, line_columns=columns)])
    assert set(not_ok) == {"invoice_partners_known", "invoice_line_files_have_costs", "storno_lines_take_original_cost",
                           "invoice_lines_numbered"}
    assert not_ok["invoice_lines_numbered"] == [{"invoice_number": pseudo.document_number("VSz-2026/00105", whole=True),
                                                 "line_count": 1, "max_line_no": 2, "missing_line_nos": [1]}]
    assert not_ok["invoice_line_files_have_costs"][0]["file_name"].startswith("vegszamla_sorok_20261013-20261019")
    assert not_ok["storno_lines_take_original_cost"] == [{
        "invoice_number": pseudo.document_number("VSz-2026/00105", whole=True), "line_no": 2,
        "item_code": pseudo.item_code("431 MLL"),
        "original_invoice_number": pseudo.document_number("VSz-2026/00104", whole=True)}]
    # without costs nothing is in the margin, yet every revenue line is there (reconcile_margin_lines passed)
    assert conn.execute("""select count(*), count(*) filter (where in_margin), count(distinct cost_source)
                           from mart_margin.fact_margin_line""").fetchone() == (len(lines) - 1, 0, 1)


def test_invoice_number_gaps(tmp_path, data_dir, test_db):
    """Invoice files loaded with their real numbers (no anonymiser report: provenance source), the
    period starting on 1 January. The samples' one counter leaves VSz-2026/00102-00103 to VSzD, and
    every series starts above 1: each is a gap in audit.invoice_numbers_continuous. No gap is known
    at first (SAMPLE_SEEDS); a gap entered in invoice_number_gap_known is no longer reported. (On
    anonymised files, as in test_invoices_build, the check stays silent: their numbers are permuted.)
    VSzD-2026/00102's Nettó HUF is 1 Ft more than its lines give, as ACTUAL rounds a few: accepted;
    2 Ft, or 1 Ft less, is not."""
    pytest.importorskip("dbt.cli.main")
    from loader.load import run as load

    paths = data_paths().ensure()
    headers, lines = invoice_rows()
    number, huf = HEADER_COLUMNS.index("Bizonylatszám"), HEADER_COLUMNS.index("Nettó HUF")
    for h in headers:
        if h[number] == "VSzD-2026/00102":
            h[huf] += 1                                  # ACTUAL rounded it 1 Ft up: accepted
    write_invoice_exports(paths.inbox, period=(date(2026, 1, 1), date(2026, 10, 19)), header_rows=headers,
                          line_rows=lines)
    for source in ("vegszamlak", "vegszamla_sorok"):
        assert load(source, test_db, paths, echo=False).loaded == 1
    success, run_id = run_dbt(test_db, "build", "--exclude", "anomaly_source_freshness")
    assert success
    warned = {uid.split(".")[2] for (uid,) in test_db.execute(
        "select unique_id from meta.dbt_result where run_id = %s and status not in ('success', 'pass')", (run_id,))}
    assert "invoice_numbers_continuous" in warned

    def gaps() -> list[tuple]:
        return sorted(test_db.execute("""select invoice_prefix, invoice_year, number_before, number_after,
                                                missing_from, missing_to, missing_count
                                         from audit.invoice_numbers_continuous""").fetchall(),
                      key=lambda g: (g[0], g[4]))
    assert gaps() == [
        ("Exp", 2026, None, "Exp-2026/00107", 1, 106, 106),
        ("VGy", 2026, None, "VGy-2026/00106", 1, 105, 105),
        ("VSz", 2026, None, "VSz-2026/00101", 1, 100, 100),
        ("VSz", 2026, "VSz-2026/00101", "VSz-2026/00104", 102, 103, 2),
        ("VSzD", 2026, None, "VSzD-2026/00102", 1, 101, 101),
    ]
    set_seed_rows(test_db, "invoice_number_gap_known", seed_rows(
        "invoice_prefix invoice_year seq_from seq_to reason", ("VSz", 2026, 102, 103, "test")))
    success, _ = run_dbt(test_db, "test", "--select", "invoice_numbers_continuous")
    assert success and ("VSz", 2026, "VSz-2026/00101", "VSz-2026/00104", 102, 103, 2) not in gaps()
    assert len(gaps()) == 4

    # Nettó HUF 1 Ft further from zero passed the build above; 2 Ft, or 1 Ft towards zero, fails it
    for wrong in (1, -2):
        test_db.execute("update core.invoice set net_huf = net_huf + %s where invoice_number = 'VSzD-2026/00102'",
                        (wrong,))
        success, _ = run_dbt(test_db, "test", "--select", "invoice_net_huf_matches_lines")
        assert not success
        test_db.execute("update core.invoice set net_huf = net_huf - %s where invoice_number = 'VSzD-2026/00102'",
                        (wrong,))
