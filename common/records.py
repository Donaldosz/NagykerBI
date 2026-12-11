"""The records of one source file, whatever its format: what the loader needs from a file.

read_records yields (record key, payload, unknown fields) for every record, in file order.
XML records come from xmlrecords, spreadsheet rows from tabular, lines of a headerless CSV from
csvrecords; all apply the same contract rules (dropped fields left out, unknown fields reported,
every value as text).
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from common.contract import Contract, ContractError
from common.csvrecords import read_csv
from common.tabular import read_table, row_key, row_to_payload
from common.xmlrecords import read_tree, record_key, record_to_dict, records

# ── Config ──────────────────────────────────────────────────────────────
MSG_NO_READER = "{source}: no reader for format {format!r} yet (xml, xlsx and csv are supported)."
# ────────────────────────────────────────────────────────────────────────


def read_records(path: Path, contract: Contract) -> Iterator[tuple[str | None, dict, list[str]]]:
    if contract.format == "xml":
        tree = read_tree(path, contract)
        for rec in records(tree, contract):
            payload, unknown = record_to_dict(rec, contract)
            yield record_key(rec, contract), payload, unknown
    elif contract.format in ("xlsx", "csv"):
        table = read_table(path, contract) if contract.format == "xlsx" else read_csv(path, contract)
        for row in table.rows:
            payload, unknown = row_to_payload(row, contract)
            yield row_key(row, contract), payload, unknown
    else:
        raise ContractError(MSG_NO_READER.format(source=contract.source_id, format=contract.format))
