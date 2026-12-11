"""Invented invoice exports in the exact shape of ACTUAL's Bizonylatkereső files.

write_invoice_exports() writes vegszamlak_<from>-<to>.xlsx and vegszamla_sorok_<from>-<to>.xlsx:
same columns, column order, sheet names and cell types as the real exports in the saved column
layouts vegszamla-export and vegszamla-sorok-export (dates and codes as text, amounts as numbers,
an empty Ikon column, Excel's _x000D_ escape in notes, trailing spaces after a delivery note). No
value belongs to a real company or person.

The amounts follow ACTUAL's rounding as measured on real exports (2026-10-22): Érték is the unit
price after the discount, not rounded; a line's Nettó összeg is Mennyiség × Érték exactly; the
header's Nettó is the sum of the lines rounded half away from zero, to forints for HUF and to cents
otherwise; Nettó HUF is the unrounded sum × Árfolyam, rounded to forints. (VAT is invented: each
line's VAT rounded, the header's the sum.) A line's costs are its item's in COSTS (HUF per unit, the
same as the item's purchase prices in tests/product_samples.py); a storno line carries the cost of
its own day (COST_ON). The cases:

  VSz-2026/00101   01001  HUF, on credit, two items and a shipping line, shipped to itself;
                          a line with a fraction of a forint
  VSzD-2026/00102  02002  EUR, online card, shipped to a third party; Nettó HUF from the unrounded
                          sum differs from Nettó × Árfolyam
  VSzD-2026/00103  02002  EUR, settled by an advance invoice: totals 0, an Előleg line
  VSz-2026/00104   00003  HUF, cancelled by 00105
  VSz-2026/00105   00003  the storno invoice of 00104 (negative)
  VGy-2026/00106   01001  weekly collective invoice; the lines sum to exactly half a forint
  Exp-2026/00107   05555  EUR outside the EU, a partner the partner fixture does not have

invoice_copies() repeats one of them for invented partners and days: for the tests that need many
invoices over time (customer status, concentration).
"""
from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from openpyxl import Workbook

HEADER_SHEET = "Bizonylat kereső -  Vevői száml"
LINES_SHEET = "actual_Bizonylat"
HEADER_COLUMNS = [   # layout vegszamla-export
    "Ikon", "Bizonylat típus", "Bizonylatszám", "Bizonylatszám 2.", "Kiállítás", "Teljesítés", "Esedékes",
    "Hová", "Partnerkód", "Fizetési mód", "Nettó", "Deviza", "Bruttó", "Előleg számla", "Megjegyzés",
    "Belső megjegyzés", "Árfolyam", "Nettó HUF", "Áfa HUF", "Bruttó HUF", "Ügynök", "Fizetve", "Cím (hová)",
    "Létrehozva", "Létrehozta", "Össz. súly", "Szállítási mód", "Sztornó státusz", "Sztornó számla",
    "Típus (sztornó<0)",
]
LINE_COLUMNS = [     # layout vegszamla-sorok-export
    "Bizonylatszám", "S.sz.", "Bizonylatszám (forrás)", "Cikkszám", "Megnevezés", "Egységár", "Érték",
    "Mennyiség", "M.E.", "ÁFA %", "Nettó összeg", "ÁFA összeg", "Bruttó összeg", "Engedmény %",
    "Sor megjegyzés", "Jegyzékszám", "Utolsó besz.ár", "Mérlegelt átlagár",
]
PARTNERS = {   # code: name, as in tests/fixtures/partner_export_sample.xml (05555 is not there)
    "01001": "Alfa Tesztelő Kft.",
    "02002": "Beta Versuchs GmbH",
    "00003": "Kecskés Tihamér Ödön",
    "05555": "Delta Trading LLC",
}
RATE_EUR = Decimal("366.31")
COSTS = {   # item code: (Utolsó besz.ár, Mérlegelt átlagár) in HUF per unit; an item not here costs 0
    "VSR 1/4": (Decimal("640.91"), Decimal("612.17")),
    "431 MLL": (Decimal("3810.5"), Decimal(0)),         # never bought at a known average: the last price
    "00.258.0": (Decimal("2405"), Decimal("2310.4")),
    "00.349.0": (Decimal(0), Decimal(0)),               # never bought: no cost at all
}
COST_ON = {   # (invoice, item code): the costs of another day (a storno carries its own day's)
    ("VSz-2026/00105", "431 MLL"): (Decimal("3902.1"), Decimal(0)),
}
INTERNAL_NOTES = {   # Belső megjegyzés: a payment provider typed by hand, a proforma closed by the system
    "VSzD-2026/00102": "Barion",
    "VSzD-2026/00103": "Előlegbekérő (proforma) lezárva: 2026.10.15 09:12:33 VPRO-2026/00675",
}
DELIVERY_NOTE_TYPE = {"VSz": "VSl", "VGy": "VSl", "VSzD": "VSl2", "Exp": "VSlE"}   # by the invoice's type

# (number, type, partner, currency, method, issue, due, order no, advance, note, agent, created by,
#  ship to, weight, shipping, paid, storno code, storno partner invoice, lines)
# line: (item code, name, unit price, quantity, discount %, VAT %, tariff number)
INVOICES = [
    ("VSz-2026/00101", "Vevői számla", "01001", "HUF", "átutalás", "2026.10.13.", "2026.11.12.", "46209", None,
     "Szállítás GLS-sel._x000D_\nKöszönjük a rendelést!", "Viszont Teszt", "tesztelek",
     "Alfa Tesztelő Kft. - HU 6000 Kecskemét, Kőrösi út 17.", 6.2, "GLS", "Nem", 0, None,
     [("VSR 1/4", 'Gyorsleürítő, 1/4"', 1234, 3, 20, 27, 84812090),
      ("431 MLL", "Kézi karos szelep, 3/2 1/8", 5410, 2, 0, 27, 84812090),
      ("GLS_szallitas", "Szállítási díj, GLS", 2500, 1, 0, 27, 6024)]),
    ("VSzD-2026/00102", "Vevői deviza számla", "02002", "EUR", "bankkártya", "2026.10.14.", "2026.10.14.", "33033",
     None, "<h2>Invoice is PAID !<h2>_x000D_\n<br>INTRA-COMMUNITY TRADE / KBAET<br>", "Deviza külföld EU WEB",
     "probabela", "Gamma Endkunde GmbH - DE 52428 Jülich, Musterweg 9", 1.3, "GLS", "Igen", 0, None,
     [("00.258.0", "Mágnestekercs 24V DC (30mm)", Decimal("8.99"), 12, 20, 0, 85059000)]),
    ("VSzD-2026/00103", "Vevői deviza számla", "02002", "EUR", "átutalás", "2026.10.15.", "2026.10.15.",
     "VR-2026/02052", "VSzE-2026/00042", "<h2>Invoice is PAID !<h2>", "Deviza külföld EU WEB", "probabela",
     "Beta Versuchs GmbH - DE 10115 Berlin, Teststraße 4", 3.9, "GLS", "Igen", 0, None,
     [("00.258.0", "Mágnestekercs 24V DC (30mm)", Decimal("8.99"), 30, 20, 0, 85059000),
      ("00.349.0", "Csatlakozó dugó 24V LED (30mm)", Decimal("6.04"), 30, 20, 0, 85369010),
      ("Előleg", "Előleg áruszállításra", Decimal("-360.72"), 1, 0, 0, None)]),
    ("VSz-2026/00104", "Vevői számla", "00003", "HUF", "átutalás", "2026.10.16.", "2026.11.05.", None, None,
     None, "Terület Teszt", "tesztelek", "Kecskés Tihamér Ödön - HU 1095 Budapest, IX. kerület, Próba utca 3.",
     0.3, "Személyes átvétel", "Igen", 1, "VSz-2026/00105",
     [("431 MLL", "Kézi karos szelep, 3/2 1/8", 5410, 3, 0, 27, 84812090)]),
    ("VSz-2026/00105", "Vevői számla", "00003", "HUF", "átutalás", "2026.10.16.", "2026.11.05.", None, None,
     "Sztornó oka: rossz cikk", "Terület Teszt", "tesztelek",
     "Kecskés Tihamér Ödön - HU 1095 Budapest, IX. kerület, Próba utca 3.", -0.3, "Személyes átvétel", "Igen",
     -1, "VSz-2026/00104",
     [("431 MLL", "Kézi karos szelep, 3/2 1/8", 5410, -3, 0, 27, 84812090)]),
    ("VGy-2026/00106", "Gyűjtőszámla", "01001", "HUF", "átutalás", "2026.10.17.", "2026.11.16.", None, None,
     None, "Viszont Teszt", "mintamarta", "Alfa Tesztelő Kft. - HU 6000 Kecskemét, Kőrösi út 17.", 14.0, "GLS",
     "Nem", 0, None,
     [("VSR 1/4", 'Gyorsleürítő, 1/4"', 1234, 51, 25, 27, 84812090),
      ("431 MLL", "Kézi karos szelep, 3/2 1/8", 5410, 4, 25, 27, 84812090)]),
    ("Exp-2026/00107", "Vevői export számla", "05555", "EUR", "átutalás", "2026.10.17.", "2026.10.17.", None, None,
     "EXTRA-COMMUNITY TRADE / EAM", "Deviza külföld", "probabela", "Delta Trading LLC - US 10001 New York, 5th Avenue 1",
     2.0, "DHL", "Igen", 0, None,
     [("00.349.0", "Csatlakozó dugó 24V LED (30mm)", Decimal("6.04"), 100, 10, 0, 85369010)]),
]
STORNO_STATUS = {0: "Normál számla", 1: "Sztornózott számla (sztornó: {other})", -1: "Sztornó számla (az eredeti: {other})"}


def _money(value: Decimal, currency: str) -> Decimal:
    quantum = Decimal(1) if currency == "HUF" else Decimal("0.01")
    return value.quantize(quantum, rounding=ROUND_HALF_UP)


def _number(value: Decimal):
    return int(value) if value == value.to_integral_value() else float(value)


def delivery_note(number: str, line_no: int, code: str) -> str | None:
    """The delivery note a line came from, as ACTUAL writes it (with trailing spaces): one per
    invoice, one per line on a weekly collective invoice (VGy); none on an advance line."""
    if code == "Előleg":
        return None
    kind, rest = number.split("-", 1)
    sequence = int(rest.split("/")[1]) - 40 + (line_no + 3 if kind == "VGy" else 0)
    return f"{DELIVERY_NOTE_TYPE[kind]}-{rest.split('/')[0]}/{sequence:05d}     "


def invoice_rows() -> tuple[list[list], list[list]]:
    """(header rows, line rows) as the two exports have them, without the header lines."""
    headers, lines = [], []
    for (number, kind, partner, currency, method, issue, due, order, advance, note, agent, user, ship_to,
         weight, shipping, paid, storno, other, items) in INVOICES:
        rate = RATE_EUR if currency == "EUR" else Decimal(1)
        line_rows, net_total, vat_total = [], Decimal(0), Decimal(0)
        for n, (code, name, price, qty, discount, vat_pct, tariff) in enumerate(items, start=1):
            price, qty = Decimal(str(price)), Decimal(str(qty))
            after = price * (1 - Decimal(discount) / 100)
            net = after * qty
            vat = _money(net * Decimal(vat_pct) / 100, currency)
            net_total += net
            vat_total += vat
            last, average = COST_ON.get((number, code), COSTS.get(code, (Decimal(0), Decimal(0))))
            line_rows.append([number, n, delivery_note(number, n, code), code, name, _number(price), _number(after),
                              _number(qty), "db", vat_pct, _number(net), _number(vat), _number(net + vat), discount,
                              None, tariff, _number(last), _number(average)])
        net_rounded = _money(net_total, currency)
        gross_total = net_rounded + vat_total
        status = STORNO_STATUS[storno].format(other=other)
        headers.append([
            "", kind, number, order, issue, issue, due, PARTNERS[partner], partner, method,
            _number(net_rounded), currency, _number(gross_total), advance or "", note or "",
            INTERNAL_NOTES.get(number, ""), _number(rate),
            _number(_money(net_total * rate, "HUF")), _number(_money(vat_total * rate, "HUF")),
            _number(_money(gross_total * rate, "HUF")), agent, paid, ship_to, f"{issue} 10:15:00", user,
            weight, shipping, status, other or "", storno,
        ])
        lines += line_rows
    return headers, lines


def invoice_copies(purchases: list[tuple[date, str]], source: str = "VSz-2026/00101") -> tuple[list[list], list[list]]:
    """(header rows, line rows) of invented purchases: for every (day, partner), a copy of the sample
    invoice `source` for that partner, issued, fulfilled and due that day, so every copy has the
    same revenue and lines. Numbered <source's prefix>-<year>/<nnnnn> in the order of the days within
    their year (on one day by partner code)."""
    headers, lines = invoice_rows()
    col = {name: HEADER_COLUMNS.index(name) for name in HEADER_COLUMNS}
    number = LINE_COLUMNS.index("Bizonylatszám")
    header = next(h for h in headers if h[col["Bizonylatszám"]] == source)
    source_lines = [line for line in lines if line[number] == source]
    prefix = source.split("-")[0]
    copies, copy_lines, sequence = [], [], {}
    for day, partner in sorted(purchases):
        sequence[day.year] = sequence.get(day.year, 0) + 1
        new_number = f"{prefix}-{day.year}/{sequence[day.year]:05d}"
        h = list(header)
        h[col["Bizonylatszám"]] = new_number
        h[col["Partnerkód"]] = partner
        h[col["Kiállítás"]] = h[col["Teljesítés"]] = h[col["Esedékes"]] = f"{day:%Y.%m.%d.}"
        h[col["Létrehozva"]] = f"{day:%Y.%m.%d.} 10:15:00"
        copies.append(h)
        copy_lines += [[new_number if i == number else v for i, v in enumerate(line)] for line in source_lines]
    return copies, copy_lines


def _write(path: Path, sheet: str, columns: list[str], rows: list[list]) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append(columns)
    for row in rows:
        ws.append(row)
    wb.save(path)
    return path


def write_invoice_exports(folder: Path, period: tuple[date, date] = (date(2026, 10, 13), date(2026, 10, 19)),
                          header_rows: list[list] | None = None, line_rows: list[list] | None = None,
                          line_columns: list[str] | None = None) -> tuple[Path, Path]:
    """Write both exports for one period into folder, named as the user saves them. line_columns:
    write only these columns of the lines (another column layout)."""
    folder.mkdir(parents=True, exist_ok=True)
    headers, lines = invoice_rows()
    lines = lines if line_rows is None else line_rows
    columns = line_columns or LINE_COLUMNS
    suffix = f"{period[0]:%Y%m%d}-{period[1]:%Y%m%d}.xlsx"
    return (_write(folder / f"vegszamlak_{suffix}", HEADER_SHEET, HEADER_COLUMNS,
                   headers if header_rows is None else header_rows),
            _write(folder / f"vegszamla_sorok_{suffix}", LINES_SHEET, columns,
                   [[row[LINE_COLUMNS.index(c)] for c in columns] for row in lines]))
