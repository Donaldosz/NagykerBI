"""Invoice exports (vegszamlak + vegszamla_sorok): anonymisation always, loading against Postgres
when BI_TEST_DSN is set (see test_db in tests/conftest.py).

The exports are the invented ones of tests/invoice_samples.py, in the real files' exact shape.
"""
from __future__ import annotations

import json
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from anonymiser.anonymise import AnonymiserError, anonymise_file
from anonymiser.pseudonyms import normalise
from common.contract import load_contract
from common.settings import data_paths
from common.tabular import read_table
from tests.conftest import run_dbt
from tests.invoice_samples import HEADER_COLUMNS, INVOICES, LINE_COLUMNS, PARTNERS, invoice_rows, write_invoice_exports

HEADER, LINES = "vegszamlak", "vegszamla_sorok"


def anonymise_both(real_dir: Path, pseudo, **kwargs) -> tuple[Path, Path]:
    header, lines = write_invoice_exports(real_dir, **kwargs)
    paths = data_paths()
    out_header, _, _ = anonymise_file(HEADER, header, paths.inbox, paths.reports, pseudo)
    out_lines, _, _ = anonymise_file(LINES, lines, paths.inbox, paths.reports, pseudo)
    return out_header, out_lines


def rows(path: Path, source: str) -> list[dict]:
    return read_table(path, load_contract(source)).rows


def fake(pseudo, number: str) -> str:
    """The pseudonymised invoice number of a real one."""
    return pseudo.document_number(number, whole=True)


def erp_rounding_misses(headers: list[dict], lines: list[dict]) -> list[str]:
    """Amounts that break ACTUAL's rounding (measured on 832 real invoices, 2026-10-22): a line's
    Nettó összeg is Mennyiség × Érték exactly; Nettó is the sum of the lines rounded half away from
    zero, to forints for HUF and to cents otherwise; Nettó HUF is that unrounded sum × Árfolyam,
    rounded to forints."""
    misses, totals = [], {}
    for line in lines:
        net = Decimal(line["Nettó összeg"])
        totals[line["Bizonylatszám"]] = totals.get(line["Bizonylatszám"], Decimal(0)) + net
        if Decimal(line["Mennyiség"]) * Decimal(line["Érték"]) != net:
            misses.append(f"{line['Bizonylatszám']}|{line['S.sz.']} Nettó összeg")
    for header in headers:
        total = totals[header["Bizonylatszám"]]
        cents = Decimal(1) if header["Deviza"] == "HUF" else Decimal("0.01")
        if total.quantize(cents, rounding=ROUND_HALF_UP) != Decimal(header["Nettó"]):
            misses.append(f"{header['Bizonylatszám']} Nettó")
        huf = (total * Decimal(header["Árfolyam"])).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        if huf != Decimal(header["Nettó HUF"]):
            misses.append(f"{header['Bizonylatszám']} Nettó HUF")
    return misses


# ── anonymisation ──

def test_nothing_real_survives(tmp_path, pseudo, data_dir):
    out_header, out_lines = anonymise_both(tmp_path / "export", pseudo)
    text = normalise(" ".join(str(v) for path, src in ((out_header, HEADER), (out_lines, LINES))
                              for row in rows(path, src) for v in row.values() if v))
    real = set(PARTNERS.values()) | {"Gamma Endkunde GmbH", "Kőrösi út 17.", "Musterweg 9", "Teststraße 4",
                                     "Próba utca 3.", "5th Avenue 1", "tesztelek", "probabela", "mintamarta",
                                     "Viszont Teszt", "Terület Teszt", "Köszönjük a rendelést", "rossz cikk",
                                     "Barion", "proforma", "VPRO-2026/00675"}
    for value in real:
        assert normalise(value) not in text, f"real value survived: {value}"
    # identifiers printed on the invoice, and the items (with them, the list price would be public)
    headers, lines = rows(out_header, HEADER), rows(out_lines, LINES)
    numbers = {n for n, *_ in INVOICES}
    assert not numbers & {r[c] for r in headers for c in ("Bizonylatszám", "Sztornó számla")}
    assert not numbers & {r["Bizonylatszám"] for r in lines}
    assert not set(PARTNERS) & {r["Partnerkód"] for r in headers}
    assert {r["Előleg számla"] for r in headers if r["Előleg számla"]} == {fake(pseudo, "VSzE-2026/00042")}
    assert not any(n in (r["Sztornó státusz"] or "") for r in headers for n in numbers)
    real_items = {item[0] for *_, items in INVOICES for item in items} - {"Előleg"}
    real_names = {item[1] for *_, items in INVOICES for item in items} - {"Előleg áruszállításra"}
    assert not real_items & {r["Cikkszám"] for r in lines} and not real_names & {r["Megnevezés"] for r in lines}
    orders = {inv[7] for inv in INVOICES if inv[7]}
    assert not orders & {r["Bizonylatszám 2."] for r in headers if r["Bizonylatszám 2."]}
    notes = {line[LINE_COLUMNS.index("Bizonylatszám (forrás)")] for line in invoice_rows()[1]} - {None}
    assert not {n.strip() for n in notes} & {r["Bizonylatszám (forrás)"] for r in lines}


def test_identifiers_keep_every_join(tmp_path, pseudo, data_dir):
    """Pseudonymised identifiers still join: lines to their invoice, a storno to its original, the
    partner to partner_export, the same item to itself; the advance item keeps its code and name."""
    out_header, out_lines = anonymise_both(tmp_path / "export", pseudo)
    headers = {r["Bizonylatszám"]: r for r in rows(out_header, HEADER)}
    lines = rows(out_lines, LINES)
    assert {r["Bizonylatszám"] for r in lines} == set(headers)
    storno = headers[fake(pseudo, "VSz-2026/00105")]
    assert storno["Sztornó számla"] == fake(pseudo, "VSz-2026/00104") in headers
    assert storno["Sztornó státusz"] == f"Sztornó számla (az eredeti: {fake(pseudo, 'VSz-2026/00104')})"
    assert headers[fake(pseudo, "VSz-2026/00101")]["Partnerkód"] == pseudo.partner_code("01001")
    assert headers[fake(pseudo, "VSz-2026/00101")]["Hová"] == f"Partner {pseudo.partner_code('01001')} Kft."
    assert all(n.split("/")[0] == fake(pseudo, n).split("/")[0] for n, *_ in INVOICES)      # type and year
    item = {(r["Bizonylatszám"], r["S.sz."]): r for r in lines}
    first, again = item[(fake(pseudo, "VSz-2026/00101"), "1")], item[(fake(pseudo, "VGy-2026/00106"), "1")]
    assert first["Cikkszám"] == again["Cikkszám"] == pseudo.item_code("VSR 1/4")             # the same item
    assert first["Megnevezés"] == again["Megnevezés"] == pseudo.item_name("VSR 1/4")
    advance = item[(fake(pseudo, "VSzD-2026/00103"), "3")]
    assert (advance["Cikkszám"], advance["Megnevezés"]) == ("Előleg", "Előleg áruszállításra")
    # delivery notes: one per invoice, one per line on a weekly collective invoice; type and year kept
    notes = {(n, s): r["Bizonylatszám (forrás)"] for (n, s), r in item.items()}
    first = fake(pseudo, "VSz-2026/00101")
    assert notes[(first, "1")] == notes[(first, "3")] == fake(pseudo, "VSl-2026/00061")
    weekly = fake(pseudo, "VGy-2026/00106")
    assert notes[(weekly, "1")] != notes[(weekly, "2")]
    assert notes[(fake(pseudo, "VSzD-2026/00102"), "1")].startswith("VSl2-2026/") and advance["Bizonylatszám (forrás)"] is None


def test_dropped_columns_are_gone(tmp_path, pseudo, data_dir):
    out_header, out_lines = anonymise_both(tmp_path / "export", pseudo)
    assert "Ikon" not in read_table(out_header, load_contract(HEADER)).headers
    line_headers = read_table(out_lines, load_contract(LINES)).headers
    assert not {"Hová", "Honnan", "Cím (hová)", "Cím (honnan)", "Megjegyzés", "Nettó"} & set(line_headers)


def test_shipping_address_keeps_place_and_partner(tmp_path, pseudo, data_dir):
    out_header, _ = anonymise_both(tmp_path / "export", pseudo)
    by_no = {r["Bizonylatszám"]: r for r in rows(out_header, HEADER)}
    own = by_no[fake(pseudo, "VSz-2026/00101")]                     # shipped to the partner itself
    assert own["Cím (hová)"].startswith(own["Hová"] + " - HU 6000 Kecskemét, ")
    third = by_no[fake(pseudo, "VSzD-2026/00102")]                  # shipped to someone else
    assert third["Cím (hová)"].startswith("Cím ") and " - DE 52428 Jülich, " in third["Cím (hová)"]
    assert by_no[fake(pseudo, "VSz-2026/00104")]["Cím (hová)"].split(", ")[0].endswith("HU 1095 Budapest")


def test_amounts_keep_the_erp_rounding(tmp_path, pseudo, data_dir):
    """The anonymised amounts obey the rounding rules the real ones do, so the reconciliation tests
    run unchanged on them: lines are factored exactly and the totals recomputed from them."""
    out_header, out_lines = anonymise_both(tmp_path / "export", pseudo)
    real_header, real_lines = (tmp_path / "export" / p.name for p in (out_header, out_lines))
    assert erp_rounding_misses(rows(real_header, HEADER), rows(real_lines, LINES)) == []      # the samples
    assert erp_rounding_misses(rows(out_header, HEADER), rows(out_lines, LINES)) == []
    report = json.loads((data_paths().reports / f"{out_header.name}.json").read_text(encoding="utf-8"))
    assert report["line_total_check"] == {"passed": True, "records": len(INVOICES), "fields": ["Nettó", "Nettó HUF"],
                                          "within_slack": 0}


def test_prices_keep_no_discount(tmp_path, pseudo, data_dir):
    """Both unit prices become the anonymised price actually charged and the discount is emptied, so
    neither a discount nor a contract price can be read back against the public list price. Every
    amount shrinks by its partner's factor; an invoice settled by an advance stays at 0."""
    out_header, out_lines = anonymise_both(tmp_path / "export", pseudo)
    real = {fake(pseudo, r["Bizonylatszám"]): r for r in rows(tmp_path / "export" / out_header.name, HEADER)}
    for line in rows(out_lines, LINES):
        assert line["Engedmény %"] is None and line["Egységár"] == line["Érték"]
    for header in rows(out_header, HEADER):
        net, real_net = Decimal(header["Nettó"]), Decimal(real[header["Bizonylatszám"]]["Nettó"])
        assert net == real_net == 0 or abs(net) < abs(real_net), header["Bizonylatszám"]


def test_same_input_same_output(tmp_path, pseudo, data_dir, monkeypatch):
    first = [rows(p, s) for p, s in zip(anonymise_both(tmp_path / "a", pseudo), (HEADER, LINES))]
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data2"))
    second = [rows(p, s) for p, s in zip(anonymise_both(tmp_path / "b", pseudo), (HEADER, LINES))]
    assert first == second


@pytest.mark.parametrize("source, missing", [(LINES, HEADER), (HEADER, LINES)])
def test_each_file_needs_the_other(tmp_path, pseudo, data_dir, source, missing):
    """The lines take their partner from the header file; the header recomputes its totals from the lines."""
    files = dict(zip((HEADER, LINES), write_invoice_exports(tmp_path / "export")))
    files[missing].unlink()
    paths = data_paths()
    with pytest.raises(AnonymiserError, match=files[missing].name):
        anonymise_file(source, files[source], paths.inbox, paths.reports, pseudo)


def test_a_line_without_an_item_keeps_a_zero_cost(tmp_path, pseudo, data_dir):
    """A cost of 0 needs no item (rule item_price); every other cost does."""
    headers, lines = invoice_rows()
    code = LINE_COLUMNS.index("Cikkszám")
    lines[2][code] = None                                   # VSz-2026/00101 line 3: shipping, cost 0
    _, line_file = write_invoice_exports(tmp_path / "export", header_rows=headers, line_rows=lines)
    paths = data_paths()
    out, _, _ = anonymise_file(LINES, line_file, paths.inbox, paths.reports, pseudo)
    line = rows(out, LINES)[2]
    assert (line["Cikkszám"], line["Utolsó besz.ár"], line["Mérlegelt átlagár"]) == (None, "0", "0")
    lines[2][LINE_COLUMNS.index("Mérlegelt átlagár")] = 100
    _, line_file = write_invoice_exports(tmp_path / "export2", period=(date(2026, 10, 20), date(2026, 10, 26)),
                                         header_rows=headers, line_rows=lines)
    with pytest.raises(AnonymiserError, match="Cikkszám"):
        anonymise_file(LINES, line_file, paths.inbox, paths.reports, pseudo)


def test_a_line_without_its_invoice_stops_the_run(tmp_path, pseudo, data_dir):
    headers, lines = invoice_rows()
    header, line_file = write_invoice_exports(tmp_path / "export", header_rows=headers[1:], line_rows=lines)
    paths = data_paths()
    with pytest.raises(AnonymiserError, match=INVOICES[0][0]):
        anonymise_file(LINES, line_file, paths.inbox, paths.reports, pseudo)


def test_an_invoice_without_lines_stops_the_run(tmp_path, pseudo, data_dir):
    headers, lines = invoice_rows()
    header, _ = write_invoice_exports(tmp_path / "export", header_rows=headers,
                                      line_rows=[line for line in lines
                                                 if line[LINE_COLUMNS.index("Bizonylatszám")] != INVOICES[0][0]])
    paths = data_paths()
    with pytest.raises(AnonymiserError, match=INVOICES[0][0]):
        anonymise_file(HEADER, header, paths.inbox, paths.reports, pseudo)


@pytest.mark.parametrize("change", ["missing", "extra"])
def test_a_missing_or_extra_line_stops_the_run(tmp_path, pseudo, data_dir, change):
    """The anonymised totals are recomputed from the anonymised lines, so header and lines would agree
    even with a line missing or extra; the real totals are checked against the real lines first."""
    headers, lines = invoice_rows()
    number, line_no = LINE_COLUMNS.index("Bizonylatszám"), LINE_COLUMNS.index("S.sz.")
    first = [i for i, line in enumerate(lines) if line[number] == INVOICES[0][0]]
    if change == "missing":                              # a middle line
        lines = [line for i, line in enumerate(lines) if i != first[1]]
    else:                                                # a copy of a line under the next line number
        extra = list(lines[first[0]])
        extra[line_no] = len(first) + 1
        lines.insert(first[-1] + 1, extra)
    header, _ = write_invoice_exports(tmp_path / "export", header_rows=headers, line_rows=lines)
    paths = data_paths()
    with pytest.raises(AnonymiserError) as stopped:
        anonymise_file(HEADER, header, paths.inbox, paths.reports, pseudo)
    assert "in 1 record(s)" in str(stopped.value)
    assert str(stopped.value).endswith(f"\n  {INVOICES[0][0]}, Nettó\n  {INVOICES[0][0]}, Nettó HUF")
    assert not list(paths.inbox.glob("*")) and not list(paths.reports.glob("*"))


@pytest.mark.parametrize("change, passes", [(+1, True), (-1, False), (+2, False)])
def test_one_forint_further_from_zero_passes(tmp_path, pseudo, data_dir, change, passes):
    """ACTUAL rounds a few EUR invoices' Nettó HUF 1 Ft further from zero (check_slack: 1 in the
    contract): the real-totals check accepts that and counts it; 1 Ft the other way, or 2 Ft, stops
    the run. The anonymised total is recomputed from the lines all the same."""
    headers, lines = invoice_rows()
    number, huf = HEADER_COLUMNS.index("Bizonylatszám"), HEADER_COLUMNS.index("Nettó HUF")
    for h in headers:
        if h[number] == "VSzD-2026/00102":
            h[huf] += change
    header, _ = write_invoice_exports(tmp_path / "export", header_rows=headers, line_rows=lines)
    paths = data_paths()
    if passes:
        _, _, report = anonymise_file(HEADER, header, paths.inbox, paths.reports, pseudo)
        assert report["line_total_check"]["within_slack"] == 1
    else:
        with pytest.raises(AnonymiserError, match="VSzD-2026/00102, Nettó HUF"):
            anonymise_file(HEADER, header, paths.inbox, paths.reports, pseudo)


def test_numbering_gaps_are_reported(tmp_path, pseudo, data_dir, capsys):
    """One counter runs through the samples, so VSz skips 00102-00103 (two VSzD invoices): a warning
    with the real numbers, counts in the report, and the file is still written."""
    header, _ = write_invoice_exports(tmp_path / "export")
    paths = data_paths()
    out, _, report = anonymise_file(HEADER, header, paths.inbox, paths.reports, pseudo)
    assert out.exists()
    assert report["sequence_check"] == {"field": "Bizonylatszám", "series": 4, "gaps": 1, "missing_numbers": 2,
                                        "unrecognised": 0}
    err = capsys.readouterr().err
    assert "VSz-2026: 2 number(s) missing between VSz-2026/00101 and VSz-2026/00104" in err
    assert "VSz-2026/00102" not in json.dumps(report)


def test_a_file_covering_1_january_starts_every_series_at_1(tmp_path, pseudo, data_dir, capsys):
    header, _ = write_invoice_exports(tmp_path / "export", period=(date(2025, 12, 29), date(2026, 1, 4)))
    paths = data_paths()
    _, _, report = anonymise_file(HEADER, header, paths.inbox, paths.reports, pseudo)
    # the first numbers are VSz 101, VSzD 102, VGy 106 and Exp 107; VSz also skips 102-103
    assert (report["sequence_check"]["gaps"], report["sequence_check"]["missing_numbers"]) == (5, 100 + 101 + 105 + 106 + 2)
    assert "VGy-2026: the file covers 1 January, so the series should start at 1, but it starts at VGy-2026/00106" \
        in capsys.readouterr().err


# ── loading (needs BI_TEST_DSN, see test_db) ──

def test_load_invoice_files(tmp_path, pseudo, data_dir, test_db):
    from loader.load import run

    anonymise_both(tmp_path / "export", pseudo)
    anonymise_both(tmp_path / "export2", pseudo, period=(date(2026, 10, 20), date(2026, 10, 20)),
                   header_rows=[], line_rows=[])                 # a day without invoices: an empty file
    paths = data_paths()
    conn = test_db
    for source, n_rows in ((HEADER, len(INVOICES)), (LINES, len(invoice_rows()[1]))):
        result = run(source, conn, paths, echo=False)
        assert (result.loaded, result.rejected, result.rows) == (2, 0, n_rows), source
        assert conn.execute(f"select count(*) from raw.{source}").fetchone()[0] == n_rows
    # sorted here, not in SQL: the database's text order depends on its collation (en_US ignores "_")
    files = sorted(conn.execute("""select source_id, file_kind, range_from, range_to, record_count, provenance,
                                          unknown_fields from meta.source_file""").fetchall(),
                   key=lambda f: (f[0], f[2]))
    assert [f[:5] for f in files] == [
        (LINES, "range", date(2026, 10, 13), date(2026, 10, 19), len(invoice_rows()[1])),
        (LINES, "range", date(2026, 10, 20), date(2026, 10, 20), 0),
        (HEADER, "range", date(2026, 10, 13), date(2026, 10, 19), len(INVOICES)),
        (HEADER, "range", date(2026, 10, 20), date(2026, 10, 20), 0),
    ]
    assert {(f[5], tuple(f[6])) for f in files} == {("anonymised", ())}
    payload = conn.execute("select payload from raw.vegszamlak where record_key = %s",
                           (fake(pseudo, "VSz-2026/00105"),)).fetchone()[0]
    assert payload["Típus (sztornó<0)"] == "-1" and payload["Sztornó számla"] == fake(pseudo, "VSz-2026/00104")
    assert "Ikon" not in payload and payload["Partnerkód"] == pseudo.partner_code("00003")
    keys = [r[0] for r in conn.execute("select record_key from raw.vegszamla_sorok order by row_id limit 2")]
    assert keys == [f"{fake(pseudo, 'VSz-2026/00101')}|1", f"{fake(pseudo, 'VSz-2026/00101')}|2"]


def test_a_gap_between_periods_is_reported(tmp_path, pseudo, data_dir, test_db):
    """Two periods with a day between them: dbt's range check warns about that day."""
    pytest.importorskip("dbt.cli.main")
    from loader.load import run

    anonymise_both(tmp_path / "a", pseudo, period=(date(2026, 10, 13), date(2026, 10, 15)))
    anonymise_both(tmp_path / "b", pseudo, period=(date(2026, 10, 17), date(2026, 10, 19)),
                   header_rows=[], line_rows=[])
    assert run(HEADER, test_db, data_paths(), echo=False).loaded == 2
    success, run_id = run_dbt(test_db, "test", "--select", "range_files_have_no_gaps")
    assert success
    assert test_db.execute("select status, failures from meta.dbt_result where run_id = %s", (run_id,)).fetchall() == [
        ("warn", 1)]
