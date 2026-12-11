"""Reading source files: spreadsheet values as raw text, and files that must be refused."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from common.contract import ContractError, load_contract
from common.records import read_records
from common.tabular import Table, cell_text, read_table, write_table
from common.xmlrecords import read_tree
from tests.conftest import FIXTURE
from tests.invoice_samples import HEADER_COLUMNS, write_invoice_exports


def test_cell_values_become_raw_text():
    assert cell_text(102728) == "102728"
    assert cell_text(102728.0) == "102728"                      # whole numbers stored as floats
    assert cell_text(215.7) == "215.7"                          # no floating-point noise
    assert cell_text(0.1 + 0.2) == "0.30000000000000004"        # …but nothing is rounded away either
    assert cell_text(-19835) == "-19835"
    assert cell_text(1e-05) == "0.00001"                        # never scientific notation
    assert cell_text(Decimal("8.990")) == "8.990"
    assert cell_text("02986") == "02986"                        # text stays text: leading zeros kept
    assert cell_text("a_x000D_\nb") == "a\r\nb"                 # Excel's escape for \r
    assert cell_text("_x005F_x000D_") == "_x000D_"              # an escaped underscore stays literal
    assert cell_text("   ") is None and cell_text("") is None and cell_text(None) is None
    assert cell_text(True) == "true"
    assert cell_text(date(2026, 10, 19)) == "2026-10-19"
    assert cell_text(datetime(2026, 10, 19, 13, 42, 22)) == "2026-10-19 13:42:22"


def test_invoice_exports_read_as_records(tmp_path: Path):
    header, lines = write_invoice_exports(tmp_path)
    contract = load_contract("vegszamlak")
    table = read_table(header, contract)
    assert table.headers == HEADER_COLUMNS
    records = list(read_records(header, contract))
    key, payload, unknown = records[0]
    assert key == "VSz-2026/00101" and unknown == []
    assert "Ikon" not in payload                                 # dropped: never reaches raw
    assert payload["Partnerkód"] == "01001" and payload["Kiállítás"] == "2026.10.13."
    storno = dict((k, p) for k, p, _ in records)["VSz-2026/00105"]
    assert storno["Nettó"] == "-16230" and storno["Típus (sztornó<0)"] == "-1"
    assert [k for k, _, _ in read_records(lines, load_contract("vegszamla_sorok"))][:2] == [
        "VSz-2026/00101|1", "VSz-2026/00101|2"]


def test_written_numbers_read_back_unchanged(tmp_path: Path):
    """write_table → read_table returns the same text. A number with more significant digits than a
    spreadsheet number holds exactly (15) is written as text; every other one as a number."""
    values = ["86.304", "-360.72", "0.000001", "47200.5", "1234567890.12345", "12345678901.234567"]
    path = tmp_path / "vegszamla_sorok_20261013-20261019.xlsx"
    write_table(path, Table(sheet="s", headers=["Nettó összeg"], rows=[{"Nettó összeg": v} for v in values],
                            numeric={"Nettó összeg"}))
    assert [r["Nettó összeg"] for r in read_table(path, load_contract("vegszamla_sorok")).rows] == values
    cells = [c.value for c in next(load_workbook(path).active.iter_cols(min_row=2))]
    assert [isinstance(v, str) for v in cells] == [False] * 5 + [True]


def _workbook(path: Path, rows: list[list]) -> Path:
    wb = Workbook()
    for row in rows:
        wb.active.append(row)
    wb.save(path)
    return path


@pytest.mark.parametrize("rows, message", [
    ([["Bizonylatszám", "Nettó", "Nettó"], ["VSz-1", 1, 2]], "appears twice"),
    ([["Bizonylatszám", None], ["VSz-1", "x"]], "no header"),
    ([[None, None], ["VSz-1", 1]], "header row"),
    ([["Bizonylatszám", "Hová"], ["VSz-1", "Viszontelad\ufffd Kft."]], r"U\+FFFD"),
])
def test_spreadsheets_that_are_refused(tmp_path: Path, rows, message):
    path = _workbook(tmp_path / "vegszamlak_20261019-20261019.xlsx", rows)
    with pytest.raises(ContractError, match=message):
        read_table(path, load_contract("vegszamlak"))


def test_not_a_spreadsheet_is_refused(tmp_path: Path):
    path = tmp_path / "vegszamlak_20261019-20261019.xlsx"
    path.write_text("not a zip file")
    with pytest.raises(ContractError, match="not a readable xlsx"):
        read_table(path, load_contract("vegszamlak"))


def test_xml_saved_with_the_wrong_encoding_is_refused(tmp_path: Path):
    """The real case: an ISO-8859-2 export opened as UTF-8 and saved; ő and ű became U+FFFD."""
    damaged = tmp_path / "partner_export.xml"
    damaged.write_bytes(FIXTURE.read_bytes().replace("Viszonteladó".encode("utf-8"), "Viszontelad\ufffd".encode("utf-8")))
    with pytest.raises(ContractError, match=r"U\+FFFD"):
        read_tree(damaged, load_contract("partner_export"))
    assert read_tree(FIXTURE, load_contract("partner_export")).getroot().tag == "partners"
