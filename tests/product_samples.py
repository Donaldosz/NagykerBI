"""Invented item exports in the exact shape of ACTUAL's files: cikk_export.xml and the item group list.

write_product_export() writes cikk_export.xml as ACTUAL does: ISO-8859-2, tabs, CRLF line ends, an
empty top-level <categories/>, the items inside <products>, special characters escaped (&amp;), and
optional elements left out where the real export leaves them out (name_en, a price's base_price).
write_category_export() writes the item group search window's Excel export. No value belongs to a
real company, item or person.

The items share their codes with the invented invoices of tests/invoice_samples.py, so the
pseudonyms and factors of both can be compared:

  VSR 1/4        quick exhaust valve: two suppliers, links to two items, a barcode, a description
  431 MLL        hand valve: no English name, never bought at a known weighted price (0)
  00.258.0       solenoid coil sold in EUR
  00.349.0       connector never bought: no -100 price
  PU-8x6-K       tube sold by the metre (cuttable), with a sale price (-1) for October
  GLS_szallitas  a shipping item (group 301)
  Előleg         the advance item (group 306): a special item, its code is kept
  Szállítási költség  a deprecated service item without a group: a special item too

The group tree has two invented brands at the top, a brand name and a customer name inside lower
group names (they must be hidden too), and the services group with generic names (kept).
"""
from __future__ import annotations

import os
from pathlib import Path
from xml.sax.saxutils import escape

from openpyxl import Workbook

ENCODING = "ISO-8859-2"
EOL = "\r\n"
EXPORT_MTIME = 1793077200             # 2026-10-27 06:00 local: a fixed {ts} for the anonymised name
SCALARS = [                           # the element order of the real export
    "primary_id", "product_id", "category_id", "name_hu", "name_en", "name_de", "description_hu", "supplier",
    "supplier_product_id", "ctn", "kn_code", "vatrate", "deliverytime", "unit", "new", "available", "weight",
    "barcode", "image", "minorderquantity", "maxorderquantity", "active", "unit1", "unit1_conversion_nr",
    "end_product", "storage_location", "min_sell_quantity", "minstock", "optstock", "maxstock", "size_width",
    "size_length", "size_height", "size_unit", "cuttable", "weighted_average_price",
]
PRICE_FIELDS = ["price_id", "net_price", "gross_price", "currency", "discount_enabled", "base_price", "active",
                "date_from", "date_until"]
LINK_FIELDS = ["productlink_id", "name_hu", "type", "extratext_hu"]
SUPPLIER_FIELDS = ["supplier_name", "supplier_product_id"]

DEFAULTS = {
    "vatrate": "27.00", "deliverytime": "15", "unit": "db", "new": "0", "available": "1", "minorderquantity": "1.0000",
    "maxorderquantity": "0.0000", "active": "1", "unit1": "db", "unit1_conversion_nr": "1.0000", "end_product": "0",
    "min_sell_quantity": "1.0000", "minstock": "0.0000", "optstock": "0.0000", "maxstock": "0.0000",
    "size_width": "0.0000", "size_length": "0.0000", "size_height": "0.0000", "size_unit": "m", "cuttable": "0",
}


def _price(price_id: int, net: str, gross: str, currency: str, base: bool = True, **extra) -> dict:
    row = {"price_id": str(price_id), "net_price": net, "gross_price": gross, "currency": currency,
           "discount_enabled": "0" if price_id == -100 else "1"}
    if base:                                          # the real export leaves base_price out of column 8
        row["base_price"] = "0.0000"
    row["active"] = "1"
    row.update(extra)
    return row


PRODUCTS = [
    {"primary_id": "3712", "product_id": "VSR 1/4", "category_id": "0112", "name_hu": 'Gyorsleürítő, 1/4"',
     "name_en": 'Quick exhaust valve, 1/4"', "description_hu": "Gyors légtelenítéshez, rézházas kivitel.",
     "supplier": "K&K Pneumatik S.R.L.", "supplier_product_id": "KK-QE-014", "ctn": "84812090",
     "kn_code": "84812090", "weight": "0.0480", "barcode": "5990000012345", "image": "k:/kepek/VSR 1_4.jpg",
     "minorderquantity": "10.0000",
     "storage_location": "B-03-2", "minstock": "10.0000", "optstock": "20.0000", "maxstock": "50.0000",
     "weighted_average_price": "612.1700",
     "prices": [_price(-100, "640.9100", "814.0000", "HUF"), _price(1, "1234.0000", "1567.1800", "HUF"),
                _price(6, "3.3700", "4.2800", "EUR"), _price(8, "3.7000", "3.7000", "EUR", base=False)],
     "productlinks": [{"productlink_id": "431 MLL", "name_hu": "Kézi karos szelep, 3/2 1/8", "type": "6"},
                      {"productlink_id": "VSR 1/8", "name_hu": 'Gyorsleürítő, 1/8"', "type": "1",
                       "extratext_hu": "Kisebb menet, azonos ház."}],
     "supplierdatas": [{"supplier_name": "K&K Pneumatik S.R.L.", "supplier_product_id": "KK-QE-014"},
                       {"supplier_name": "Delta Valves Ltd.", "supplier_product_id": "DV 7714"}]},
    {"primary_id": "8412", "product_id": "431 MLL", "category_id": "0111", "name_hu": "Kézi karos szelep, 3/2 1/8",
     "supplier": "K&K Pneumatik S.R.L.", "supplier_product_id": "KK-431-MLL", "ctn": "84812090",
     "kn_code": "84812090", "weight": "0.2100", "minstock": "4.0000", "optstock": "8.0000", "maxstock": "12.0000",
     "weighted_average_price": "0.0000",
     "prices": [_price(-100, "3810.5000", "4839.3400", "HUF"), _price(1, "5410.0000", "6870.7000", "HUF"),
                _price(6, "14.7600", "18.7500", "EUR"), _price(8, "16.2000", "16.2000", "EUR", base=False)],
     "productlinks": [{"productlink_id": "VSR 1/4", "name_hu": 'Gyorsleürítő, 1/4"', "type": "6"}],
     "supplierdatas": [{"supplier_name": "K&K Pneumatik S.R.L.", "supplier_product_id": "KK-431-MLL"}]},
    {"primary_id": "512", "product_id": "00.258.0", "category_id": "021", "name_hu": "Mágnestekercs 24V DC (30mm)",
     "name_en": "Solenoid coil 24V DC (30mm)", "supplier": "Béta Fluid Kft.", "supplier_product_id": "00.258.0",
     "ctn": "85059000", "kn_code": "85059000", "weight": "0.0950", "weighted_average_price": "2310.4000",
     "prices": [_price(-100, "2405.0000", "3054.3500", "HUF"), _price(1, "3990.0000", "5067.3000", "HUF"),
                _price(6, "10.9000", "13.8400", "EUR"), _price(8, "11.2400", "11.2400", "EUR", base=False)],
     "supplierdatas": [{"supplier_name": "Béta Fluid Kft.", "supplier_product_id": "00.258.0"}]},
    {"primary_id": "513", "product_id": "00.349.0", "category_id": "022", "name_hu": "Csatlakozó dugó 24V LED (30mm)",
     "name_en": "Connector plug 24V LED (30mm)", "supplier": "Béta Fluid Kft.", "supplier_product_id": "00.349.0",
     "ctn": "85369010", "kn_code": "85369010", "weight": "0.0200", "weighted_average_price": "0.0000",
     "prices": [_price(1, "2650.0000", "3365.5000", "HUF"), _price(6, "7.2400", "9.1900", "EUR"),
                _price(8, "7.5500", "7.5500", "EUR", base=False)],
     "supplierdatas": [{"supplier_name": "Béta Fluid Kft.", "supplier_product_id": "00.349.0"}]},
    {"primary_id": "9001", "product_id": "PU-8x6-K", "category_id": "023", "name_hu": "PU tömlő 8x6, kék",
     "name_en": "PU tube 8x6, blue", "supplier": "Delta Valves Ltd.", "supplier_product_id": "PU0806BL",
     "ctn": "39173200", "kn_code": "39173200", "unit": "m", "unit1": "m", "weight": "0.0300", "cuttable": "1",
     "minstock": "100.0000", "optstock": "200.0000", "maxstock": "500.0000", "weighted_average_price": "205.3300",
     "prices": [_price(-100, "220.5000", "280.0400", "HUF"), _price(1, "420.0000", "533.4000", "HUF"),
                _price(-1, "380.0000", "482.6000", "HUF", date_from="2026.10.01", date_until="2026.10.31"),
                _price(6, "1.1500", "1.4600", "EUR"), _price(8, "1.2700", "1.2700", "EUR", base=False)],
     "productlinks": [{"productlink_id": "PU-8x6-F", "name_hu": "PU tömlő 8x6, fekete", "type": "1"}],
     "supplierdatas": [{"supplier_name": "Delta Valves Ltd.", "supplier_product_id": "PU0806BL"}]},
    {"primary_id": "77", "product_id": "GLS_szallitas", "category_id": "301", "name_hu": "Szállítási díj, GLS",
     "supplier": "Saját", "supplier_product_id": "GLS", "ctn": "6024", "weighted_average_price": "0.0000",
     "prices": [_price(1, "2500.0000", "3175.0000", "HUF"), _price(6, "6.8000", "8.6400", "EUR"),
                _price(8, "7.5000", "7.5000", "EUR", base=False)],
     "supplierdatas": [{"supplier_name": "Saját", "supplier_product_id": "GLS"}]},
    {"primary_id": "78", "product_id": "Előleg", "category_id": "306", "name_hu": "Előleg áruszállításra",
     "supplier": "Saját", "supplier_product_id": "Előleg", "vatrate": "0.00", "weighted_average_price": "0.0000",
     "prices": [_price(1, "0.0000", "0.0000", "HUF"), _price(8, "0.0000", "0.0000", "EUR", base=False)],
     "supplierdatas": [{"supplier_name": "Saját", "supplier_product_id": "Előleg"}]},
    {"primary_id": "79", "product_id": "Szállítási költség", "category_id": "0",
     "name_hu": "Szállítási költség",
     "supplier": "Saját", "supplier_product_id": "", "vatrate": "0.00", "weighted_average_price": "0.0000",
     "prices": [_price(1, "1500.0000", "1500.0000", "HUF"), _price(8, "4.0000", "4.0000", "EUR", base=False)],
     "productlinks": [{"productlink_id": "GLS_szallitas", "name_hu": "Szállítási díj, GLS", "type": "1"}],
     "supplierdatas": [{"supplier_name": "Saját", "supplier_product_id": ""}]},
]
SUPPLIERS = {"K&K Pneumatik S.R.L.", "Delta Valves Ltd.", "Béta Fluid Kft.", "Saját"}

CATEGORY_SHEET = "Kereső ablak -  Cikkcsoport "
CATEGORY_COLUMNS = ["<CikkCsoportID>", "<CikkID>", "<ParentCikkcsoportID>", "Név", "Kód", "Megjegyzés", "Útvonal",
                    "Aktív"]
CATEGORIES = [   # id, parent, name, code, note, path, active
    (10, 0, "Alfa Pneumatik", "01", "", "", "Igen"),
    (11, 10, "Szelep", "011", "", "Alfa Pneumatik", "Igen"),
    (12, 11, "Kézi szelep", "0111", "", "Alfa Pneumatik » Szelep", "Igen"),
    (13, 11, "Gyorsleürítő", "0112", "Kipufogó szelepek", "Alfa Pneumatik » Szelep", "Igen"),
    (14, 10, "Alfa Pneumatik speciális termék", "012", "", "Alfa Pneumatik", "Igen"),
    (15, 14, "Gamma busz speciális termék", "0121", "Egyedi gyártás a Gamma Busz Zrt.-nek",
     "Alfa Pneumatik » Alfa Pneumatik speciális termék", "Nem"),
    (20, 0, "Béta Fluid", "02", "Elektromos alkatrészek", "", "Igen"),
    (21, 20, "Mágnestekercs", "021", "", "Béta Fluid", "Igen"),
    (22, 20, "Csatlakozó dugó", "022", "", "Béta Fluid", "Igen"),
    (23, 20, "Tömlő", "023", "", "Béta Fluid", "Igen"),
    (30, 0, "Szolgáltatás", "30", "Szállítási, kezelési költségek", "", "Igen"),
    (31, 30, "Szállítási költség", "301", "", "Szolgáltatás", "Igen"),
    (36, 30, "Előleg", "306", "", "Szolgáltatás", "Igen"),
]


def _element(tag: str, value: str, indent: str) -> str:
    return f"{indent}<{tag}/>" if value == "" else f"{indent}<{tag}>{escape(value)}</{tag}>"


def _list(tag: str, item_tag: str, fields: list[str], rows: list[dict], indent: str) -> list[str]:
    if not rows:
        return [f"{indent}<{tag}/>"]
    lines = [f"{indent}<{tag}>"]
    for row in rows:
        lines.append(f"{indent}\t<{item_tag}>")
        lines += [_element(f, row[f], indent + "\t\t") for f in fields if f in row]
        lines.append(f"{indent}\t</{item_tag}>")
    return lines + [f"{indent}</{tag}>"]


def product_xml(products: list[dict] | None = None, extra_root: str = "") -> bytes:
    """The export as ACTUAL writes it. extra_root is inserted under <transaction> (for tests)."""
    lines = [f'<?xml version="1.0" encoding="{ENCODING}"?>', "<transaction>", "\t<categories/>"]
    if extra_root:
        lines.append(extra_root)
    lines.append("\t<products>")
    for product in PRODUCTS if products is None else products:
        p = {**DEFAULTS, **product}
        lines.append("\t\t<product>")
        lines += [_element(f, p[f], "\t\t\t") for f in SCALARS if p.get(f) is not None]
        lines += _list("prices", "price", PRICE_FIELDS, p.get("prices", []), "\t\t\t")
        lines.append("\t\t\t<extradatas/>")
        lines += _list("productlinks", "productlink", LINK_FIELDS, p.get("productlinks", []), "\t\t\t")
        lines += ["\t\t\t<attachments/>", "\t\t\t<categories/>"]
        lines += _list("supplierdatas", "supplierdata", SUPPLIER_FIELDS, p.get("supplierdatas", []), "\t\t\t")
        lines.append("\t\t</product>")
    lines += ["\t</products>", "</transaction>", ""]
    return EOL.join(lines).encode(ENCODING)


def write_product_export(folder: Path, products: list[dict] | None = None, name: str = "cikk_export.xml",
                         extra_root: str = "") -> Path:
    """Write cikk_export.xml into folder, with a fixed modification time (it gives the {ts})."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(product_xml(products, extra_root))
    os.utime(path, (EXPORT_MTIME, EXPORT_MTIME))
    return path


def write_category_export(folder: Path, rows: list[tuple] | None = None) -> Path:
    """Write the item group search window's Excel export as the user saves it: cikkcsoportok.xlsx."""
    folder.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = CATEGORY_SHEET
    ws.append(CATEGORY_COLUMNS)
    for cid, parent, name, code, note, path, active in CATEGORIES if rows is None else rows:
        ws.append([cid, 0, parent, name, code, note, path, active])
    target = folder / "cikkcsoportok.xlsx"
    wb.save(target)
    os.utime(target, (EXPORT_MTIME, EXPORT_MTIME))
    return target
