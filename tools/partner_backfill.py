"""One-time backfill: ACTUAL's partner list (Excel) → a file in the partner_export XML structure.

The scheduled partner export only contains partners with a central email address. The others
are exported once, by hand, from ACTUAL's partner list to Excel. This tool writes them as
partner_export_backfill_<ts>.xml, so the anonymiser (uni phase) and the loader treat them like
any other partner_export file, and meta.source_file records them as file_kind 'backfill'.

The Excel holds less than the XML: one address (the partner's own) and one contact, and names
where the XML has codes (partner group, price column, payment method). This tool only changes the
format: it writes the names as they are (partnergroup_name, price_name, payment_method_name) and
dbt matches them to codes (core.partner_observation), so a better mapping is a rebuild, never a new
conversion. What the Excel does not have (address_id, contact_id, own_contact_name, position) is
left out, not invented.

The input and the output are real data: both must stay outside the repository.

Usage (from the repo root, with the venv active):
  python -m tools.partner_backfill "F:\\BI-system\\exports\\partnerek_email_nelkul.xlsx"
  python -m tools.partner_backfill "<file>.xlsx" --ts 2026_10_14_09_00_00
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from common.contract import Contract, ContractError, TS_FORMAT, load_contract
from common.settings import LOCAL_TZ, REPO_ROOT

# ── Config ──────────────────────────────────────────────────────────────
SOURCE_ID = "partner_export"
SHEET = None                        # sheet name; None = the first sheet
HEADER_ROW = 1                      # row of the column headers
PARTNER_CODE_WIDTH = 5              # codes Excel turned into numbers get their leading zeros back
AMOUNT_DECIMALS = 4                 # as ACTUAL writes amounts in the XML ("0.0000")

COLUMNS = {                         # meaning → Excel column header, exactly as in the file
    "partnerid": "<PartnerID>",
    "partner_id": "Partnerkód",
    "name": "Partner neve",
    "email": "E-mail",
    "partnergroup_name": "Csoport név",
    "price_name": "Alapért. ároszlop név (vevő)",
    "currency": "Devizanem",
    "zipcode": "Ir.szám",
    "city": "Helység neve",
    "street": "Cím (utca, házszám)",
    "country": "Ország",
    "county": "Megye",
    "description": "Megjegyzés",
    "payment_name": "Fizetési mód",
    "open_invoice_amount": "Nyitott számlák össz.",
    "credit_limit": "Hitelkeret",
    "vat_hu": "Adószám (magyar)",
    "vat_eu": "Adószám (EU)",
    "vat_other": "Adószám (egyéb)",
    "contact_name": "Kapcsolattartó",
    "contact_email": "Kapcst. e-mail",
    "contact_mobile": "Kapcst. tel2",
    "phone": "Telefon1",
}
NAMES = {                           # names written as they are, for dbt to match: XML element → column
    "partnergroup_name": "partnergroup_name",
    "price_name": "price_name",
    "payment_method_name": "payment_name",
}
OWN_ADDRESS = {"address_type": "1", "address_type_name": "Székhely", "default_address": "1"}

MSG_INSIDE_REPO = "{path} is inside the repository. Real data must stay outside it."
MSG_EXISTS = "{path} already exists; not overwriting."
MSG_NO_SHEET = "Sheet {sheet!r} not found; the file has: {sheets}."
MSG_MISSING_COLUMNS = ("Columns not found in row {row}: {cols}. The headers must match COLUMNS in the "
                       "config block exactly.")
MSG_NO_CODE = "Rows without a partner code: {rows}."
MSG_DUPLICATES = "Partner codes appearing more than once: {codes}."
MSG_BAD_NUMBER = "Not a number in column {col!r}, row {row}. Fix the cell, then run again."
MSG_NOTHING = "No partner left to write ({skipped} rows skipped because they have an email address)."
MSG_DONE = ("{written} partners written → {output}\n"
            "skipped: {skipped} rows with an email address (those come with the regular export)\n"
            "names dbt will match to codes:\n{names}\n"
            "next, uni phase:  python -m anonymiser.anonymise {source} \"{output}\"\n"
            "next, production: copy the file into data\\inbox and run  python -m loader.load {source}")
# ────────────────────────────────────────────────────────────────────────


class BackfillError(RuntimeError):
    pass


def _text(value) -> str | None:
    """A cell as text; numbers Excel stored as 1234.0 come back as 1234; empty becomes None."""
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    return text or None


def _code(value) -> str | None:
    text = _text(value)
    return text.zfill(PARTNER_CODE_WIDTH) if text and text.isdigit() else text


def _amount(value, column: str, row: int) -> str | None:
    if _text(value) is None:
        return None
    try:
        if isinstance(value, (int, float)):
            number = Decimal(str(value))
        else:
            number = Decimal(str(value).replace("\u00a0", "").replace(" ", "").replace(",", "."))
    except InvalidOperation:
        raise BackfillError(MSG_BAD_NUMBER.format(col=COLUMNS[column], row=row)) from None
    return f"{number:.{AMOUNT_DECIMALS}f}"


def _add(parent: ET.Element, tag: str, value: str | None) -> None:
    """Add a leaf only when it has a value: ACTUAL leaves empty elements out, too."""
    if value is not None:
        ET.SubElement(parent, tag).text = value


def read_rows(path: Path) -> list[tuple[int, dict]]:
    """(Excel row number, {meaning: cell value}) for every non-empty row."""
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        if SHEET is not None and SHEET not in wb.sheetnames:
            raise BackfillError(MSG_NO_SHEET.format(sheet=SHEET, sheets=", ".join(wb.sheetnames)))
        ws = wb[SHEET] if SHEET is not None else wb.worksheets[0]
        rows = ws.iter_rows(min_row=HEADER_ROW, values_only=True)
        header = [_text(h) or "" for h in next(rows, ())]
        missing = [h for h in COLUMNS.values() if h not in header]
        if missing:
            raise BackfillError(MSG_MISSING_COLUMNS.format(row=HEADER_ROW, cols=", ".join(missing)))
        index = {key: header.index(h) for key, h in COLUMNS.items()}
        result = []
        for n, values in enumerate(rows, start=HEADER_ROW + 1):
            if all(_text(v) is None for v in values):
                continue
            result.append((n, {key: values[i] if i < len(values) else None for key, i in index.items()}))
        return result
    finally:
        wb.close()


def convert(rows: list[tuple[int, dict]], contract: Contract) -> tuple[ET.Element, Counter, dict[str, Counter]]:
    stats: Counter = Counter()
    names: dict[str, Counter] = {tag: Counter() for tag in NAMES}         # for the summary
    codes: Counter = Counter()
    no_code: list[int] = []

    root = ET.Element(contract.xml_root)
    for n, r in rows:
        code = _code(r["partner_id"])
        if code is None:
            no_code.append(n)
            continue
        if _text(r["email"]):
            stats["skipped"] += 1
            continue
        codes[code] += 1

        named = {tag: _text(r[column]) for tag, column in NAMES.items()}
        for tag, value in named.items():
            if value:
                names[tag][value] += 1
        vat = next((v for v in (_text(r["vat_hu"]), _text(r["vat_eu"]), _text(r["vat_other"])) if v), None)
        name = _text(r["name"])
        zipcode, city, street = _text(r["zipcode"]), _text(r["city"]), _text(r["street"])

        partner = ET.SubElement(root, contract.xml_record)
        _add(partner, "partnerid", _text(r["partnerid"]))
        _add(partner, "partner_id", code)
        _add(partner, "name", name)
        _add(partner, "partnergroup_name", named["partnergroup_name"])
        _add(partner, "price_name", named["price_name"])
        _add(partner, "currency", _text(r["currency"]))
        _add(partner, "zipcode", zipcode)
        _add(partner, "city", city)
        _add(partner, "street", street)
        _add(partner, "description", _text(r["description"]))
        _add(partner, "payment_method_name", named["payment_method_name"])
        _add(partner, "open_invoice_amount", _amount(r["open_invoice_amount"], "open_invoice_amount", n))
        _add(partner, "credit_limit", _amount(r["credit_limit"], "credit_limit", n))
        _add(partner, "vatnumber", vat)
        ET.SubElement(partner, "partnergroups")

        address = ET.SubElement(ET.SubElement(partner, "partneraddresses"), "partneraddress")
        _add(address, "address_name", name)
        for tag, value in OWN_ADDRESS.items():
            _add(address, tag, value)
        _add(address, "zipcode", zipcode)
        _add(address, "city", city)
        _add(address, "street", street)
        _add(address, "country", _text(r["country"]))
        _add(address, "county", _text(r["county"]))
        _add(address, "tel1", _text(r["phone"]))

        contacts = ET.SubElement(partner, "partnercontacts")
        contact = {"contact_name": _text(r["contact_name"]), "mobil": _text(r["contact_mobile"]),
                   "email": _text(r["contact_email"])}
        if any(contact.values()):
            el = ET.SubElement(contacts, "partnercontact")
            _add(el, "default_contact", "1")
            for tag, value in contact.items():
                _add(el, tag, value)
        stats["written"] += 1

    errors = []
    if no_code:
        errors.append(MSG_NO_CODE.format(rows=", ".join(map(str, no_code[:50]))))
    duplicates = [c for c, k in codes.items() if k > 1]
    if duplicates:
        errors.append(MSG_DUPLICATES.format(codes=", ".join(duplicates[:50])))
    if errors:
        raise BackfillError("\n".join(errors))
    if not stats["written"]:
        raise BackfillError(MSG_NOTHING.format(skipped=stats["skipped"]))
    return root, stats, names


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Convert ACTUAL's partner list (Excel) into a partner_export backfill file.")
    ap.add_argument("input", type=Path, help="the Excel file (outside the repo)")
    ap.add_argument("--ts", help="export time YYYY_MM_DD_HH_MM_SS (default: the file's modification time)")
    args = ap.parse_args(argv)

    try:
        source = args.input.resolve()
        if source.is_relative_to(REPO_ROOT):
            raise BackfillError(MSG_INSIDE_REPO.format(path=source))
        if args.ts:
            exported_at = datetime.strptime(args.ts, TS_FORMAT).replace(tzinfo=LOCAL_TZ)
        else:
            exported_at = datetime.fromtimestamp(source.stat().st_mtime, tz=LOCAL_TZ)
        contract = load_contract(SOURCE_ID)
        output = source.parent / contract.build_file_name(exported_at, "backfill")
        if output.exists():
            raise BackfillError(MSG_EXISTS.format(path=output))

        root, stats, names = convert(read_rows(source), contract)
        tree = ET.ElementTree(root)
        ET.indent(tree, space="  ")
        tree.write(output, encoding="utf-8", xml_declaration=True)
    except (BackfillError, ContractError, InvalidFileException, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    summary = "\n".join(f"  {tag}: " + (", ".join(f"{k} ({v})" for k, v in found.most_common()) or "none")
                        for tag, found in names.items())
    print(MSG_DONE.format(written=stats["written"], output=output, skipped=stats["skipped"],
                          names=summary, source=SOURCE_ID))
    return 0


if __name__ == "__main__":
    sys.exit(main())
