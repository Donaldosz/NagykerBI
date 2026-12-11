"""Invented payment exports in the exact shape of ACTUAL's "Vevői számlák teljesítései" list.

write_payment_export() writes vevoi_szamlak_teljesitesei_<from>-<to>.xlsx with the columns, column
order, sheet name and cell types of the real export in the saved layout fizetes-export: dates and
codes as text, the matching time with a one-digit hour before 10 (as ACTUAL writes it; before 2023
the day only), amounts as numbers. One row is an invoice as it stood when the file was exported (see payment_state()).

The rows describe invoices of tests/invoice_samples.py (their header rows give partner, currency,
dates and amounts) or, for advance invoices, which no invoice export has, an ADVANCES entry. No
value belongs to a real company or person.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook

from tests.invoice_samples import HEADER_COLUMNS, RATE_EUR

SHEET = "Vevői számlák teljesítései"
COLUMNS = [   # layout fizetes-export
    "Pontozás ideje", "Típus", "Fizetési mód", "Számlaszám", "Partnerkód", "Kiállítás", "Teljesítés", "Esedékes",
    "Fizetés dátum", "Összeg", "Devizanem", "Egyenleg", "Egyenleg HUF", "Összeg HUF", "Pontozott összeg (dev.)",
    "Pontozott összeg HUF",
]
METHOD_NAMES = {   # the invoice export writes a payment method in lower case, this list capitalised
    "átutalás": "Átutalás", "bankkártya": "Bankkártya", "előre utalás - kiegyenlítve": "Előre utalás - Kiegyenlítve",
}
# advance invoices (VSzE): partner, currency, gross total, issue = fulfilment = due date
ADVANCES = {
    "VSzE-2026/00042": ("02002", "EUR", Decimal("360.72"), "2026.10.10."),    # deducted on VSzD-2026/00103
    "VSzE-2024/00007": ("02002", "EUR", Decimal("250"), "2024.05.10."),       # paid long ago, cleaned up later
    "VSzE-2022/00011": ("00003", "HUF", Decimal("40000"), "2022.03.01."),     # matched when ACTUAL kept no time
}


def _number(value: Decimal):
    return int(value) if value == value.to_integral_value() else float(value)


def invoice_facts(headers: list[list]) -> dict[str, dict]:
    """Invoice number → what a payment row repeats from the invoice export's header row."""
    col = {name: HEADER_COLUMNS.index(name) for name in HEADER_COLUMNS}
    facts = {}
    for h in headers:
        facts[h[col["Bizonylatszám"]]] = {
            "kind": "Vevői számla", "method": METHOD_NAMES.get(h[col["Fizetési mód"]], h[col["Fizetési mód"]]),
            "partner": h[col["Partnerkód"]], "issue": h[col["Kiállítás"]], "fulfilment": h[col["Teljesítés"]],
            "due": h[col["Esedékes"]], "currency": h[col["Deviza"]],
            "total": Decimal(str(h[col["Bruttó"]])), "total_huf": Decimal(str(h[col["Bruttó HUF"]])),
        }
    for number, (partner, currency, total, day) in ADVANCES.items():
        rate = RATE_EUR if currency == "EUR" else Decimal(1)
        facts[number] = {"kind": "Vevői előlegszámla", "method": "Átutalás", "partner": partner, "issue": day,
                         "fulfilment": day, "due": day, "currency": currency, "total": total,
                         "total_huf": (total * rate).quantize(Decimal(1))}
    return facts


def payment_state(fact: dict, number: str, matched_at: str, paid_on: str, paid: Decimal | None = None,
                  fx_open_huf: Decimal = Decimal(0), kind: str | None = None) -> list:
    """One export row: the invoice after `paid` (default: all) was matched, the latest at matched_at
    with Fizetés dátum paid_on. fx_open_huf: on a foreign-currency invoice paid in full, the HUF the
    unbooked exchange difference leaves open (negative: a gain). Matched amounts are written
    positive, also on a negative invoice; Egyenleg HUF shows 0 instead of a negative balance."""
    total, total_huf, currency = fact["total"], fact["total_huf"], fact["currency"]
    paid = total if paid is None else paid
    balance = total - paid
    if currency == "HUF":
        matched_foreign, matched_huf = Decimal(0), abs(paid)
    else:
        rate = total_huf / total if total else Decimal(1)
        matched_foreign = abs(paid)
        matched_huf = abs(total_huf) - fx_open_huf if balance == 0 else (abs(paid) * rate).quantize(Decimal(1))
    balance_huf = max(abs(total_huf) - matched_huf, Decimal(0)) if total >= 0 else Decimal(0)
    return [matched_at, kind or fact["kind"], fact["method"], number, fact["partner"], fact["issue"],
            fact["fulfilment"], fact["due"], paid_on, _number(total), currency, _number(balance),
            _number(balance_huf), _number(total_huf), _number(matched_foreign), _number(matched_huf)]


def write_payment_export(folder: Path, period: tuple[date, date], rows: list[list]) -> Path:
    """Write one payment export for a matching period into folder, named as the user saves it."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"vevoi_szamlak_teljesitesei_{period[0]:%Y%m%d}-{period[1]:%Y%m%d}.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    ws.append(COLUMNS)
    for row in rows:
        ws.append(row)
    wb.save(path)
    return path
