"""Headerless CSV exports (keszlet_export, szabad_szr_export, visszaigazolas): reading, refusing,
anonymising and writing them back, and the contract check of the csv block."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from anonymiser.anonymise import anonymise_file
from anonymiser.pseudonyms import plain
from common.contract import ContractError, load_contract
from common.csvrecords import read_csv, write_csv
from common.records import read_records
from common.settings import data_paths
from common.tabular import Table
from tests.stock_samples import (CONFIRMATION, UNKNOWN_CODE, stock_line, write_confirmation_export,
                                 write_free_order_export, write_stock_export)
from tools.check_contracts import check_csv

STOCK = {"VSR 1/4": 10, "PU-8x6-K": 120, UNKNOWN_CODE: "7,5", "Előleg": 0}     # 7,5: a decimal comma


def test_stock_lines_read_as_records(tmp_path: Path):
    assert stock_line("VSR 1/4", 10) == "VSR 1/4;10;VSR 1/4;,,,,"        # padded to 4 commas
    assert stock_line(UNKNOWN_CODE, "7,5") == f"{UNKNOWN_CODE};7,5;{UNKNOWN_CODE};"   # 4 in the codes: no padding
    records = list(read_records(write_stock_export(tmp_path, STOCK), load_contract("keszlet_export")))
    assert [(k, p, u) for k, p, u in records] == [
        (code, {"product_id": code, "quantity": str(qty)}, []) for code, qty in STOCK.items()]   # supplier dropped

    orders = list(read_records(write_free_order_export(tmp_path, {"VSR 1/4": 20}), load_contract("szabad_szr_export")))
    assert orders == [("VSR 1/4", {"product_id": "VSR 1/4", "quantity": "20"}, [])]
    lines = list(read_records(write_confirmation_export(tmp_path, CONFIRMATION), load_contract("visszaigazolas")))
    assert lines[0] == ("SZR-2026/00017|00.258.0|2026.11.02", {"product_id": "00.258.0", "quantity": "50",
                        "confirmed_date": "2026.11.02", "order_number": "SZR-2026/00017"}, [])


@pytest.mark.parametrize("content, message", [
    (b"VSR 1/4;10;VSR;1/4;,,,\r\n", "4 fields, the contract lists 3"),       # a ';' inside a value
    (b"VSR 1/4;10;\r\n", "2 fields, the contract lists 3"),                  # a column missing
    (b"VSR 1/4;10;VSR 1/4;x,,,\r\n", "after the last field"),                # not padding
    ("Szelep ő;10;Szelep ő;,,,,\r\n".encode("utf-8"), "bytes are UTF-8"),     # re-saved or UTF-8 after all
    ("Szelep �;10;x;,,,,\r\n".encode("utf-8"), "replacement character"),
])
def test_csv_files_that_are_refused(tmp_path: Path, content: bytes, message: str):
    path = tmp_path / "keszlet_export.csv"
    path.write_bytes(content)
    with pytest.raises(ContractError, match=message):
        read_csv(path, load_contract("keszlet_export"))


def test_accented_codes_read_in_the_contracts_encoding(tmp_path: Path):
    path = tmp_path / "keszlet_export.csv"
    path.write_bytes("Szelep ő;10;Szelep ő;,,,,\r\n\r\n".encode("iso-8859-2"))   # a blank line is skipped
    assert read_csv(path, load_contract("keszlet_export")).rows == [
        {"product_id": "Szelep ő", "quantity": "10", "supplier_product_id": "Szelep ő"}]


def test_written_csv_reads_back(tmp_path: Path):
    contract = load_contract("keszlet_export")
    rows = [{"product_id": "Cikk 0a1b", "quantity": "40"}, {"product_id": "Előleg", "quantity": "0"}]
    path = tmp_path / "keszlet_export_2026_11_18_18_00_00.csv"
    write_csv(path, Table(sheet="", headers=["product_id", "quantity", "supplier_product_id"], rows=rows), contract)
    assert path.read_bytes() == "Cikk 0a1b;40;;\r\nElőleg;0;;\r\n".encode("iso-8859-2")   # dropped column empty
    assert [{k: v for k, v in r.items() if v} for r in read_csv(path, contract).rows] == rows
    with pytest.raises(ContractError, match="delimiter"):
        write_csv(path, Table(sheet="", headers=["product_id"], rows=[{"product_id": "a;b"}]), contract)


def test_anonymised_stock_file(tmp_path: Path, pseudo, data_dir):
    paths = data_paths()
    out, _, report = anonymise_file("keszlet_export", write_stock_export(tmp_path, STOCK), paths.inbox,
                                    paths.reports, pseudo)
    assert out.name.startswith("keszlet_export_") and report["dropped"] == {"supplier_product_id": len(STOCK)}
    rows = read_csv(out, load_contract("keszlet_export")).rows
    def scaled(code, qty):                      # × the quantity factor; a decimal comma stays one
        value = plain(Decimal(str(qty).replace(",", ".")) * pseudo.quantity_factor(code))
        return value.replace(".", ",") if "," in str(qty) else value
    expected = {("Előleg" if code == "Előleg" else pseudo.item_code(code)): scaled(code, qty)
                for code, qty in STOCK.items()}
    assert {r["product_id"]: r["quantity"] for r in rows} == expected
    assert all(r["supplier_product_id"] is None for r in rows)
    assert not any(code.encode("iso-8859-2") in out.read_bytes() for code in STOCK if code != "Előleg")

    confirmations, _, _ = anonymise_file("visszaigazolas", write_confirmation_export(tmp_path, CONFIRMATION),
                                         paths.inbox, paths.reports, pseudo)
    numbers = {r["order_number"] for r in read_csv(confirmations, load_contract("visszaigazolas")).rows}
    assert numbers == {pseudo.document_number("SZR-2026/00017", whole=True),
                       pseudo.document_number("SZR-2026/00021", whole=True)}
    assert all(n.startswith("SZR-2026/") for n in numbers)


def test_contract_check_of_the_csv_block():
    names = {"product_id", "quantity"}
    assert check_csv({"columns": ["product_id", "quantity", "supplier_product_id"], "trailer": ",*"},
                     names, {"supplier_product_id"}) == []
    errors = check_csv({"columns": ["product_id", "extra"], "delimiter": ";;", "trailer": ",+"}, names, set())
    assert len(errors) == 4          # extra is neither a field nor dropped; quantity has no column; delimiter; trailer
    assert check_csv({}, names, set()) == ["format csv: csv.columns must list the field names in file order"]
