"""Reading and writing spreadsheet exports (xlsx) record by record: the tabular twin of xmlrecords.

One record is one data row below the header row; its fields are the column headers, exactly as
the source writes them. Values are kept as text, as in raw: numbers without floating-point noise,
Excel's _xHHHH_ escapes decoded, empty or whitespace-only cells as None. Nothing is typed or
renamed here — that happens in dbt staging. A file the reader cannot trust (not an xlsx, a
duplicate or missing header, a replacement character) is refused, never repaired.
"""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

from common.contract import Contract, ContractError
from common.xmlrecords import MSG_REPLACED, REPLACEMENT_CHAR

# ── Config ──────────────────────────────────────────────────────────────
DEFAULT_HEADER_ROW = 1
TRUE_TEXT, FALSE_TEXT = "true", "false"
EXACT_DIGITS = 15              # significant digits a spreadsheet number (a double) always keeps exactly
MSG_NOT_XLSX = "{name}: not a readable xlsx file ({error})."
MSG_NO_SHEET = "{name}: no sheet named {sheet!r} (it has: {sheets})."
MSG_EMPTY_HEADER = "{name}: the header row ({row}) is empty."
MSG_DUPLICATE_HEADER = "{name}: the column header {header!r} appears twice."
MSG_NO_HEADER = "{name}: column {column} has a value in row {row} but no header."
# ────────────────────────────────────────────────────────────────────────

_ESCAPE = re.compile(r"_x([0-9A-Fa-f]{4})_")       # Excel's escape for characters such as \r
_NUMBER = re.compile(r"-?\d+(\.\d+)?")


@dataclass
class Table:
    sheet: str
    headers: list[str]
    rows: list[dict[str, str | None]]
    numeric: set[str] = field(default_factory=set)  # columns holding number cells (kept as numbers on write)


def cell_text(value) -> str | None:
    """A cell value as raw-layer text."""
    if value is None:
        return None
    if isinstance(value, bool):
        return TRUE_TEXT if value else FALSE_TEXT
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (float, Decimal)):
        d = Decimal(repr(value)) if isinstance(value, float) else value    # repr: the shortest exact form
        return format(d.normalize() if d == d.to_integral_value() else d, "f")
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, (date, time)):
        return value.isoformat()
    text = _ESCAPE.sub(lambda m: chr(int(m[1], 16)), str(value))
    return None if text.strip() == "" else text


def read_table(path: Path, contract: Contract) -> Table:
    opts = contract.data.get("xlsx") or {}
    header_row = int(opts.get("header_row") or DEFAULT_HEADER_ROW)
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except (InvalidFileException, zipfile.BadZipFile, KeyError, OSError) as exc:
        raise ContractError(MSG_NOT_XLSX.format(name=path.name, error=exc)) from None
    try:
        sheet = opts.get("sheet")
        if sheet and sheet not in wb.sheetnames:
            raise ContractError(MSG_NO_SHEET.format(name=path.name, sheet=sheet, sheets=", ".join(wb.sheetnames)))
        ws = wb[sheet] if sheet else wb.worksheets[0]
        ws.reset_dimensions()                       # exported files may state wrong dimensions
        rows = ws.iter_rows(min_row=header_row, values_only=True)
        headers = [None if v is None else (cell_text(v) or "").strip() or None for v in next(rows, ())]
        if not any(headers):
            raise ContractError(MSG_EMPTY_HEADER.format(name=path.name, row=header_row))
        seen: set[str] = set()
        for h in headers:
            if h is not None and h in seen:
                raise ContractError(MSG_DUPLICATE_HEADER.format(name=path.name, header=h))
            if h is not None:
                seen.add(h)

        table = Table(sheet=ws.title, headers=[h for h in headers if h is not None], rows=[])
        for n, values in enumerate(rows, start=header_row + 1):
            texts = [cell_text(v) for v in values]
            if all(t is None for t in texts):
                continue                             # blank lines (e.g. below the data)
            row: dict[str, str | None] = {h: None for h in table.headers}
            for i, (value, text) in enumerate(zip(values, texts)):
                if text is None:
                    continue
                h = headers[i] if i < len(headers) else None
                if h is None:
                    raise ContractError(MSG_NO_HEADER.format(name=path.name, column=get_column_letter(i + 1), row=n))
                if REPLACEMENT_CHAR in text:
                    raise ContractError(MSG_REPLACED.format(name=path.name))
                if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
                    table.numeric.add(h)
                row[h] = text
            table.rows.append(row)
        return table
    finally:
        wb.close()


def row_key(row: dict[str, str | None], contract: Contract) -> str | None:
    values = [row.get(k) for k in contract.primary_key]
    if any(v is None for v in values):
        return None
    return "|".join(v.strip() for v in values)


def row_to_payload(row: dict[str, str | None], contract: Contract) -> tuple[dict, list[str]]:
    """One row as a JSON-ready dict: dropped columns left out, the others as text or None.
    Returns the dict and the columns the contract does not know (schema drift)."""
    payload: dict[str, str | None] = {}
    unknown: list[str] = []
    for header, value in row.items():
        if contract.is_dropped(header):
            continue
        if not contract.is_known(header):
            unknown.append(header)
        payload[header] = value
    return payload, unknown


def write_table(path: Path, table: Table) -> None:
    """Write a table as a one-sheet xlsx. Values of numeric columns go back as numbers."""
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(table.sheet)
    ws.append(table.headers)
    for row in table.rows:
        ws.append([_cell_value(row.get(h), h in table.numeric) for h in table.headers])
    wb.save(path)


def _cell_value(text: str | None, numeric: bool):
    """A number for a numeric column, unless a spreadsheet number (a double, 15 significant digits)
    could not hold it exactly: then text, so the value reads back unchanged."""
    if text is None:
        return None
    if numeric and _NUMBER.fullmatch(text) and len(Decimal(text).as_tuple().digits) <= EXACT_DIGITS:
        return int(text) if "." not in text else Decimal(text)
    return text
