"""Reading and writing headerless CSV exports (ACTUAL's webshop module): the delimited twin of tabular.

The file has no header row: csv.columns in the contract names the fields in file order. Every field
ends with the delimiter (two fields read "a;b;"), and csv.trailer says what may follow the last
one (a regular expression for the whole rest of the line; default: nothing). A line with another
number of fields, or anything else after the last delimiter, is refused: a value holding the
delimiter would otherwise shift the fields silently. Values are kept as text, as in raw; an empty
or whitespace-only field is None. Blank lines are skipped.

The encoding comes from the contract. A file whose bytes do not fit it is refused, never guessed:
an 8-bit contract (ISO-8859-2) refuses a file that is UTF-8 (a re-saved copy, or ACTUAL writing
UTF-8 after all), and a UTF-8 contract refuses bytes that are not UTF-8.
"""
from __future__ import annotations

import re
from pathlib import Path

from common.contract import Contract, ContractError
from common.tabular import Table
from common.xmlrecords import MSG_REPLACED, REPLACEMENT_CHAR, UTF8_NAMES

# ── Config ──────────────────────────────────────────────────────────────
DEFAULT_DELIMITER = ";"
DEFAULT_TRAILER = ""                # nothing after the last field's delimiter
LINE_END = "\r\n"                   # what ACTUAL writes; written back the same way
MSG_NO_COLUMNS = "{source}: format csv needs csv.columns, the field names in file order."
MSG_NOT_TEXT = "{name} is not {encoding} text ({error})."
MSG_UTF8 = ("{name}: the contract says {encoding}, but the file's bytes are UTF-8: it was re-saved, or the "
            "export writes UTF-8. Use the original file; if ACTUAL itself writes UTF-8, set the "
            "contract's encoding to UTF-8.")
MSG_FIELDS = ("{name}, line {line}: {found} fields, the contract lists {expected} (csv.columns). A value "
              "holding {delimiter!r}, or the export changed: compare the line with the contract.")
MSG_TRAILER = ("{name}, line {line}: {rest!r} after the last field, the contract allows only "
               "{trailer!r} (csv.trailer).")
MSG_UNWRITABLE = "{field} {value!r}: holds the delimiter or a line break, the file could not be read back."
# ────────────────────────────────────────────────────────────────────────


def _options(contract: Contract) -> tuple[list[str], str, re.Pattern[str]]:
    opts = contract.data.get("csv") or {}
    columns = [str(c) for c in opts.get("columns") or []]
    if not columns:
        raise ContractError(MSG_NO_COLUMNS.format(source=contract.source_id))
    delimiter = str(opts.get("delimiter") or DEFAULT_DELIMITER)
    trailer = re.compile(str(opts.get("trailer") or DEFAULT_TRAILER))
    return columns, delimiter, trailer


def _decode(path: Path, contract: Contract) -> str:
    data = path.read_bytes()
    if REPLACEMENT_CHAR.encode("utf-8") in data:
        raise ContractError(MSG_REPLACED.format(name=path.name))
    encoding = contract.data.get("encoding") or "UTF-8"
    if encoding.lower() not in UTF8_NAMES and not data.isascii():
        try:                                          # real ISO-8859-2 text is never valid UTF-8
            data.decode("utf-8")
        except UnicodeDecodeError:
            pass
        else:
            raise ContractError(MSG_UTF8.format(name=path.name, encoding=encoding))
    try:
        return data.decode(encoding)
    except (UnicodeDecodeError, LookupError) as exc:
        raise ContractError(MSG_NOT_TEXT.format(name=path.name, encoding=encoding, error=exc)) from None


def read_csv(path: Path, contract: Contract) -> Table:
    columns, delimiter, trailer = _options(contract)
    table = Table(sheet="", headers=columns, rows=[])
    for n, line in enumerate(_decode(path, contract).split("\n"), start=1):
        line = line.removesuffix("\r")
        if line == "":
            continue                                  # the newline at the end, blank lines
        parts = line.split(delimiter)
        if len(parts) != len(columns) + 1:
            raise ContractError(MSG_FIELDS.format(name=path.name, line=n, found=len(parts) - 1,
                                                  expected=len(columns), delimiter=delimiter))
        if not trailer.fullmatch(parts[-1]):
            raise ContractError(MSG_TRAILER.format(name=path.name, line=n, rest=parts[-1],
                                                   trailer=trailer.pattern))
        table.rows.append({c: (None if v.strip() == "" else v) for c, v in zip(columns, parts)})
    return table


def write_csv(path: Path, table: Table, contract: Contract) -> None:
    """Write rows in the contract's layout and encoding, every column in place (a missing or
    dropped one empty) and nothing after the last delimiter, so the trailer pattern must allow that."""
    columns, delimiter, _ = _options(contract)
    lines = []
    for row in table.rows:
        values = [row.get(c) or "" for c in columns]
        for c, v in zip(columns, values):
            if delimiter in v or "\n" in v or "\r" in v:
                raise ContractError(MSG_UNWRITABLE.format(field=c, value=v))
        lines.append(delimiter.join(values) + delimiter + LINE_END)
    path.write_bytes("".join(lines).encode(contract.data.get("encoding") or "UTF-8"))
