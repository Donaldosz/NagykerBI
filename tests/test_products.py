"""Item exports (cikk_export + cikkcsoportok): anonymisation always, loading against Postgres when
BI_TEST_DSN is set (see test_db in tests/conftest.py).

The exports are the invented ones of tests/product_samples.py, in the real files' exact shape; their
items share codes with the invented invoices of tests/invoice_samples.py.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

import pytest

from anonymiser.anonymise import AnonymiserError, anonymise_file
from anonymiser.pseudonyms import QUANTITY_FACTORS, normalise
from common.contract import ContractError, load_contract
from common.settings import SettingsError, anon_cost_factor_range, anon_list_factor_range, data_paths
from common.tabular import read_table
from common.xmlrecords import read_tree
from tests.conftest import COST_RANGE, LIST_RANGE
from tests.invoice_samples import COST_ON, INVOICES, write_invoice_exports
from tests.product_samples import (CATEGORIES, PRODUCTS, SUPPLIERS, product_xml, write_category_export,
                                   write_product_export)

PRODUCTS_SOURCE, GROUPS_SOURCE, HEADER, LINES = "cikk_export", "cikkcsoportok", "vegszamlak", "vegszamla_sorok"
KEPT = set(load_contract(PRODUCTS_SOURCE).sensitive_rule("product_id")["with"]["keep"])
KEPT_GROUPS = set(load_contract(GROUPS_SOURCE).sensitive_rule("Név")["with"]["keep"])
REAL = {p["product_id"]: p for p in PRODUCTS}


def anonymise_products(folder: Path, pseudo, products: list[dict] | None = None) -> Path:
    paths = data_paths()
    real = write_product_export(folder, products)
    return anonymise_file(PRODUCTS_SOURCE, real, paths.inbox, paths.reports, pseudo, full=True)[0]


def anonymise_groups(folder: Path, pseudo) -> Path:
    paths = data_paths()
    return anonymise_file(GROUPS_SOURCE, write_category_export(folder), paths.inbox, paths.reports, pseudo)[0]


def anonymise_invoices(folder: Path, pseudo) -> list[dict]:
    header, lines = write_invoice_exports(folder)
    paths = data_paths()
    anonymise_file(HEADER, header, paths.inbox, paths.reports, pseudo)
    out, _, _ = anonymise_file(LINES, lines, paths.inbox, paths.reports, pseudo)
    return read_table(out, load_contract(LINES)).rows


def items(path: Path) -> dict[str, ET.Element]:
    return {p.findtext("product_id"): p for p in ET.parse(path).getroot().iter("product")}


def prices(product: ET.Element) -> dict[str, ET.Element]:
    return {p.findtext("price_id"): p for p in product.iter("price")}


def by_real_code(path: Path, pseudo) -> dict[str, ET.Element]:
    """The anonymised items by their real code."""
    fake = {code if code in KEPT else pseudo.item_code(code): code for code in REAL}
    return {fake[code]: el for code, el in items(path).items()}


def prices_of(product: dict, price_id: str) -> dict:
    """One price row of an invented item."""
    return next(p for p in product["prices"] if p["price_id"] == price_id)


def real_lines() -> list[tuple[str, str, Decimal, Decimal, str]]:
    """(invoice, item code, quantity, unit price after discount, currency) of every invented line."""
    out = []
    for number, _, _, currency, *_, lines in INVOICES:
        for code, _, price, qty, discount, *_ in lines:
            out.append((number, code, Decimal(str(qty)), Decimal(str(price)) * (1 - Decimal(discount) / 100), currency))
    return out


# ── anonymisation ──

def test_nothing_real_survives(tmp_path, pseudo, data_dir):
    """No item code, name, supplier, part number, barcode or free text survives; only the special
    items keep their code; image and sizes are dropped; internal ids keep their length."""
    out = anonymise_products(tmp_path / "export", pseudo)
    text = normalise(out.read_text(encoding="utf-8"))
    real = set(SUPPLIERS)
    for p in PRODUCTS:
        if p["product_id"] not in KEPT:
            real |= {p["product_id"], p["name_hu"], p.get("name_en") or p["name_hu"]}
            real |= {link["productlink_id"] for link in p.get("productlinks", [])}
            real |= {link["name_hu"] for link in p.get("productlinks", [])}
        real |= {s["supplier_product_id"] for s in p["supplierdatas"] if s["supplier_product_id"] not in ("", *KEPT)}
    real |= {"5990000012345", "rézházas", "kepek", "azonos ház"}           # barcode, description, image, link note
    for value in real:
        assert normalise(value) not in text, f"real value survived: {value}"
    anonymised = items(out)
    assert set(anonymised) & set(REAL) == KEPT & set(REAL)                 # only the special items keep their code
    vsr = by_real_code(out, pseudo)["VSR 1/4"]
    assert vsr.find("image") is None and vsr.find("size_width") is None    # dropped
    assert not vsr.findtext("barcode") and vsr.findtext("storage_location") == "B-03-2"
    assert [p.findtext("primary_id") for p in anonymised.values()] != [p["primary_id"] for p in PRODUCTS]
    for code, product in by_real_code(out, pseudo).items():
        assert len(product.findtext("primary_id")) == len(REAL[code]["primary_id"])


def test_pseudonyms_match_across_sources(tmp_path, pseudo, data_dir):
    """An item has the same pseudonym on the invoice lines, in the item export and in the links that
    name it; a supplier the same as default supplier and in the supplier list."""
    out = anonymise_products(tmp_path / "export", pseudo)
    lines = anonymise_invoices(tmp_path / "invoices", pseudo)
    anonymised = items(out)
    for line in lines:
        assert line["Cikkszám"] in anonymised, line["Cikkszám"]
        assert line["Megnevezés"] == anonymised[line["Cikkszám"]].findtext("name_hu")
    vsr = by_real_code(out, pseudo)["VSR 1/4"]
    links = {link.findtext("productlink_id"): link.findtext("name_hu") for link in vsr.iter("productlink")}
    mll = anonymised[pseudo.item_code("431 MLL")]
    assert links[pseudo.item_code("431 MLL")] == mll.findtext("name_hu")   # a link names the item's pseudonyms
    assert vsr.findtext("supplier") == vsr.find("supplierdatas/supplierdata").findtext("supplier_name")
    assert vsr.findtext("supplier") == mll.findtext("supplier")            # the same supplier on two items
    part_numbers = {s.findtext("supplier_product_id") for s in vsr.iter("supplierdata")}
    assert vsr.findtext("supplier_product_id") in part_numbers
    for code in KEPT & set(REAL):                                          # special items: code and name kept
        assert anonymised[code].findtext("name_hu") == REAL[code]["name_hu"]


def test_quantity_factor_is_one_per_item(tmp_path, pseudo, data_dir):
    """Every quantity of an item is × its quantity factor, in every source; its unit weight ÷ the same,
    so quantity × weight stays real. Kept items have factor 1."""
    out = by_real_code(anonymise_products(tmp_path / "export", pseudo), pseudo)
    lines = anonymise_invoices(tmp_path / "invoices", pseudo)
    factors: dict[str, set[Decimal]] = {}
    for (_, code, qty, _, _), line in zip(real_lines(), lines):
        factors.setdefault(code, set()).add(Decimal(line["Mennyiség"]) / qty)
    for code, product in out.items():
        real = REAL[code]
        if Decimal(real["minstock"] if "minstock" in real else 0):
            factors.setdefault(code, set()).add(Decimal(product.findtext("minstock")) / Decimal(real["minstock"]))
        if Decimal(real.get("weight") or 0):
            factors.setdefault(code, set()).add(Decimal(real["weight"]) / Decimal(product.findtext("weight")))
        assert product.findtext("min_sell_quantity") == "1.0000"          # minimums stay real
    assert all(len(f) == 1 and f <= set(map(Decimal, QUANTITY_FACTORS)) for f in factors.values()), factors
    assert all(factors[code] == {1} for code in KEPT if code in factors)
    assert len({f for fs in factors.values() for f in fs}) > 1            # the test key gives several factors


def test_prices_keep_their_order(tmp_path, pseudo, data_dir):
    """An anonymised list price stays above every anonymised price charged for the item, and its
    purchase price below, as in the real data; within one item, every list price shares one factor
    and every purchase price another, and gross / net is exact. The costs on an invoice line are
    the item's purchase prices, anonymised alike in both sources."""
    out = by_real_code(anonymise_products(tmp_path / "export", pseudo), pseudo)
    lines = anonymise_invoices(tmp_path / "invoices", pseudo)
    checked = 0
    for (number, code, _, real_paid, currency), line in zip(real_lines(), lines):
        if code in KEPT:
            continue
        real_list = Decimal(prices_of(REAL[code], "1" if currency == "HUF" else "8")["net_price"])
        anon_list = Decimal(prices(out[code])["1" if currency == "HUF" else "8"].findtext("net_price"))
        paid = Decimal(line["Érték"])
        assert real_list >= real_paid and anon_list >= paid, (code, currency)
        if currency == "HUF":
            cost = Decimal(prices(out[code])["-100"].findtext("net_price")) if "-100" in prices(out[code]) else None
            if cost is not None:
                assert cost < paid, code
        if (number, code) not in COST_ON:                   # a storno carries its own day's cost
            item_prices = prices(out[code])
            last = Decimal(item_prices["-100"].findtext("net_price")) if "-100" in item_prices else 0
            assert Decimal(line["Utolsó besz.ár"]) == last, (number, code)
            assert Decimal(line["Mérlegelt átlagár"]) == Decimal(out[code].findtext("weighted_average_price"))
        checked += 1
    assert checked >= 8
    for code, product in out.items():
        q = Decimal(REAL[code]["weight"]) / Decimal(product.findtext("weight")) if REAL[code].get("weight") else None
        ratios = {}
        for price_id, price in prices(product).items():
            real = prices_of(REAL[code], price_id)
            net, gross = Decimal(price.findtext("net_price")), Decimal(price.findtext("gross_price"))
            if Decimal(real["net_price"]):
                assert gross / net == Decimal(real["gross_price"]) / Decimal(real["net_price"])
                ratios.setdefault("cost" if price_id == "-100" else "list", set()).add(net / Decimal(real["net_price"]))
        wap = Decimal(REAL[code]["weighted_average_price"])
        if wap:
            ratios.setdefault("cost", set()).add(Decimal(product.findtext("weighted_average_price")) / wap)
        assert all(len(r) == 1 for r in ratios.values()), (code, ratios)
        if q and code not in KEPT:
            assert all(LIST_RANGE[0] <= r * q <= LIST_RANGE[1] for r in ratios.get("list", ()))
            assert all(COST_RANGE[0] <= r * q <= COST_RANGE[1] for r in ratios.get("cost", ()))


def test_a_new_price_column_stops_the_run(tmp_path, pseudo, data_dir):
    product = {**PRODUCTS[0], "prices": PRODUCTS[0]["prices"] + [{"price_id": "-101", "net_price": "1.0000",
                                                                   "gross_price": "1.2700", "currency": "HUF"}]}
    with pytest.raises(AnonymiserError, match=r"price_id '-101'.*VSR 1/4|VSR 1/4.*price_id '-101'"):
        anonymise_products(tmp_path / "export", pseudo, [product])


@pytest.mark.parametrize("change, error, message", [
    (lambda xml: xml.replace(b"\t<categories/>", b"\t<categories><category><category_id>1</category_id>"
                             b"</category></categories>", 1), ContractError, "holds data"),
    (lambda xml: xml.replace(b"\t<products>", b"\t<news>1</news>\r\n\t<products>", 1), ContractError,
     "unexpected element <news>"),
    (lambda xml: xml.replace(b"<extradatas/>", b"<extradatas><extradata><name_hu>x</name_hu></extradata>"
                             b"</extradatas>", 1), AnonymiserError, "extradatas/extradata"),
])
def test_data_outside_the_contract_stops_the_run(tmp_path, pseudo, data_dir, change, error, message):
    """The empty lists are watched: data in any of them, or an element the contract does not know,
    stops the anonymiser before anything is written."""
    real = write_product_export(tmp_path / "export")
    real.write_bytes(change(real.read_bytes()))
    paths = data_paths()
    with pytest.raises(error, match=message):
        anonymise_file(PRODUCTS_SOURCE, real, paths.inbox, paths.reports, pseudo, full=True)
    assert not list(paths.inbox.iterdir())


def test_a_resaved_export_is_refused(tmp_path):
    """The real case: an ISO-8859-2 export saved by an editor as UTF-8, with the old declaration kept."""
    real = write_product_export(tmp_path / "export")
    contract = load_contract(PRODUCTS_SOURCE)
    assert len(read_tree(real, contract).getroot().find("products")) == len(PRODUCTS)
    real.write_bytes(product_xml().decode("ISO-8859-2").encode("utf-8"))
    with pytest.raises(ContractError, match="bytes are UTF-8"):
        read_tree(real, contract)


def test_group_names_are_hidden_but_the_tree_holds(tmp_path, pseudo, data_dir):
    """Every group name is hidden except the generic ones kept; the path of names still matches the
    groups it names; codes, ids and the active flag stay."""
    rows = read_table(anonymise_groups(tmp_path / "export", pseudo), load_contract(GROUPS_SOURCE)).rows
    real = {r[0]: r for r in CATEGORIES}
    by_id = {int(r["<CikkCsoportID>"]): r for r in rows}
    assert set(by_id) == set(real)
    text = normalise(" ".join(str(v) for r in rows for v in r.values() if v))
    for cid, parent, name, code, note, path, active in CATEGORIES:
        row = by_id[cid]
        assert (int(row["<ParentCikkcsoportID>"]), row["Kód"], row["Aktív"]) == (parent, code, active)
        assert (row["Név"] == name) == (name in KEPT_GROUPS)
        if name not in KEPT_GROUPS:
            assert normalise(name) not in text, name
        if note:
            assert normalise(note) not in text and row["Megjegyzés"].startswith("Megjegyzés ")
        ancestors, p = [], parent
        while p:
            ancestors.insert(0, by_id[p]["Név"])
            p = real[p][1]
        assert (row["Útvonal"] or "") == " » ".join(ancestors), cid
    assert "<CikkID>" not in rows[0]
    for word in ("alfa pneumatik", "gamma"):                    # a brand and a customer inside lower names
        assert word not in text


def test_factor_ranges_are_checked(monkeypatch):
    """A cost factor must stay below every partner factor, a list factor at 1 or above; no range
    has a default."""
    for name, value in (("ANON_FACTOR_MIN", "0.6"), ("ANON_FACTOR_MAX", "0.97"), ("ANON_COST_FACTOR_MIN", "0.4"),
                        ("ANON_COST_FACTOR_MAX", "0.6"), ("ANON_LIST_FACTOR_MAX", "1.3")):
        monkeypatch.setenv(name, value)
    with pytest.raises(SettingsError, match="ANON_COST_FACTOR"):
        anon_cost_factor_range()
    monkeypatch.setenv("ANON_COST_FACTOR_MAX", "0.55")
    assert anon_cost_factor_range()[1] == Decimal("0.55")
    monkeypatch.setenv("ANON_LIST_FACTOR_MIN", "0.95")
    with pytest.raises(SettingsError, match="ANON_LIST_FACTOR"):
        anon_list_factor_range()
    for value in ("", "x", "NaN"):                              # left empty, mistyped, not a number
        monkeypatch.setenv("ANON_LIST_FACTOR_MIN", value)
        with pytest.raises(SettingsError, match="ANON_LIST_FACTOR_MIN is missing"):
            anon_list_factor_range()
    monkeypatch.delenv("ANON_LIST_FACTOR_MIN")
    with pytest.raises(SettingsError, match="ANON_LIST_FACTOR_MIN is missing"):
        anon_list_factor_range()


# ── loading (needs BI_TEST_DSN, see test_db) ──

def test_load_items_and_groups(tmp_path, pseudo, data_dir, test_db):
    from loader.load import run

    out = anonymise_products(tmp_path / "export", pseudo)
    anonymise_groups(tmp_path / "export", pseudo)
    paths = data_paths()
    conn = test_db
    for source, n_rows in ((PRODUCTS_SOURCE, len(PRODUCTS)), (GROUPS_SOURCE, len(CATEGORIES))):
        result = run(source, conn, paths, echo=False)
        assert (result.loaded, result.rejected, result.rows) == (1, 0, n_rows), source
    files = {r[0]: r[1:] for r in conn.execute(
        "select source_id, file_kind, file_name, provenance, unknown_fields from meta.source_file").fetchall()}
    assert files[PRODUCTS_SOURCE] == ("full", out.name, "anonymised", [])
    assert files[GROUPS_SOURCE][0] == "full" and files[GROUPS_SOURCE][3] == []    # a full source: every file is
    payload = conn.execute("select payload from raw.cikk_export where record_key = %s",
                           (pseudo.item_code("VSR 1/4"),)).fetchone()[0]
    assert payload["product_id"] == pseudo.item_code("VSR 1/4") and payload["category_id"] == "0112"
    assert [p["price_id"] for p in payload["prices"]] == ["-100", "1", "6", "8"]
    assert len(payload["productlinks"]) == 2 and len(payload["supplierdatas"]) == 2
    assert payload["extradatas"] == [] and payload["attachments"] == [] and payload["categories"] == []
    assert "image" not in payload and "size_width" not in payload
    group = conn.execute("select payload from raw.cikkcsoportok where record_key = '13'").fetchone()[0]
    assert group["Kód"] == "0112" and "<CikkID>" not in group
