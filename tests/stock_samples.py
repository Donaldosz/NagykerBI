"""Invented stock and supplier order exports: headerless CSV files as ACTUAL's webshop module writes
them (ISO-8859-2, CRLF, every field ended by ';'). Item codes are those of tests/product_samples.py,
plus two that no item file has. No real values."""
from __future__ import annotations

from pathlib import Path

ENCODING = "iso-8859-2"
LINE_END = "\r\n"
STOCK_COMMAS = 4            # every keszlet_export line holds exactly this many commas (padding after the last ';')
UNKNOWN_CODE = "PU 6,35/4,35N"      # in no item file; its two commas twice fill the line: no padding
                                    # (its quantity 7,5 has a decimal comma, as a metre-sold item's)
NEW_CODE = "VSR 1/8"                # in no item file either; first in the stock on 3 Nov


def stock_line(code: str, quantity, supplier_code: str | None = None) -> str:
    """code;quantity;supplier code; and the commas the line lacks."""
    text = f"{code};{quantity};{supplier_code or code};"
    return text + "," * max(0, STOCK_COMMAS - text.count(","))


def _write(path: Path, lines: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes("".join(line + LINE_END for line in lines).encode(ENCODING))
    return path


def write_stock_export(folder: Path, stock: dict[str, object], name: str = "keszlet_export.csv") -> Path:
    return _write(folder / name, [stock_line(code, qty) for code, qty in stock.items()])


def write_free_order_export(folder: Path, orders: dict[str, object], name: str = "szabad_szr_export.csv") -> Path:
    return _write(folder / name, [f"{code};{qty};" for code, qty in orders.items()])


def write_confirmation_export(folder: Path, lines: list[tuple[str, object, str, str]],
                              name: str = "visszaigazolas.csv") -> Path:
    """(item code, quantity, confirmed date YYYY.MM.DD, supplier order number) per line."""
    return _write(folder / name, [f"{code};{qty};{day};{order};" for code, qty, day, order in lines])


# The scenario of tests/test_dbt_stock.py: complete stock files at the end of four days (2 Nov
# arrives last), open supplier orders on two days, one confirmation.
STOCK = {
    "S1": ("2026-10-30", {"VSR 1/4": 10, "431 MLL": 5, "00.258.0": 0, "PU-8x6-K": 120, UNKNOWN_CODE: "7,5"}),
    "S2": ("2026-10-31", {"VSR 1/4": 8, "431 MLL": 5, "00.258.0": 0, "PU-8x6-K": 120, UNKNOWN_CODE: "7,5"}),
    "S3": ("2026-11-03", {"VSR 1/4": 8, "431 MLL": 5, "00.258.0": 12, NEW_CODE: 3, UNKNOWN_CODE: "7,5"}),
    "S4": ("2026-11-02", {"VSR 1/4": 6, "431 MLL": 5, "00.258.0": 0, "PU-8x6-K": 120, UNKNOWN_CODE: "7,5"}),
}
FREE_ORDERS = {
    "F1": ("2026-10-30", {"VSR 1/4": 20, "00.258.0": 50}),
    "F2": ("2026-11-03", {"VSR 1/4": 20}),                    # 00.258.0's order arrived
}
CONFIRMATION = [("00.258.0", 50, "2026.11.02", "SZR-2026/00017"), ("VSR 1/4", 20, "2026.11.20", "SZR-2026/00021"),
                ("VSR 1/4", 5, "2026.12.04", "SZR-2026/00021")]
