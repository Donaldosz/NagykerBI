"""Pseudonyms of identifiers printed on documents: partner codes, document numbers, items.

They replace keys, so two different real values must never get the same pseudonym (a merged key
would silently merge two partners or invoices), and the same value must get the same one in every
file and source (or joins break).
"""
from __future__ import annotations

import csv

import pytest

from anonymiser.pseudonyms import Pseudonymiser
from common.contract import load_contract
from common.settings import REPO_ROOT
from tests.conftest import FACTOR_MAX, FACTOR_MIN, OTHER_KEY

SPECIAL_ITEMS = REPO_ROOT / "dbt" / "seeds" / "special_item.csv"


@pytest.mark.parametrize("length", [1, 2, 3, 4, 5])
def test_partner_codes_are_a_permutation(pseudo, length):
    """Every code of a length gets a different code of the same length, leading zeros included."""
    codes = [str(n).zfill(length) for n in range(10 ** length)]
    fakes = [pseudo.partner_code(code) for code in codes]
    assert len(set(fakes)) == len(codes)
    assert all(len(f) == length and f.isdigit() for f in fakes)


def test_partner_codes_depend_on_the_key(pseudo):
    other = Pseudonymiser(OTHER_KEY, FACTOR_MIN, FACTOR_MAX)
    codes = [f"{n:05d}" for n in range(0, 100000, 997)]
    assert sum(pseudo.partner_code(c) == other.partner_code(c) for c in codes) <= 1
    assert pseudo.partner_code(" 01001 ") == pseudo.partner_code("01001")


def test_document_numbers_keep_type_and_year(pseudo):
    """Type and year stay (VSz-2026/…); the sequence is permuted within them, so numbers stay unique."""
    numbers = [f"VSz-2026/{n:05d}" for n in range(0, 100000, 37)]
    fakes = [pseudo.document_number(n, whole=True) for n in numbers]
    assert len(set(fakes)) == len(numbers)
    assert all(f.startswith("VSz-2026/") and len(f) == len("VSz-2026/00000") for f in fakes)
    assert pseudo.document_number("VSz-2026/00101", whole=True) != pseudo.document_number("VSzD-2026/00101", whole=True)
    # a type with a digit (the delivery note of an EU invoice), and the trailing spaces ACTUAL writes
    assert pseudo.document_number("VSl2-2026/00012", whole=True).startswith("VSl2-2026/")
    assert pseudo.document_number("VSlE-2026/00066     ", whole=True) == pseudo.document_number("VSlE-2026/00066", whole=True)


def test_document_numbers_inside_text(pseudo):
    one = pseudo.document_number("VSz-2026/00105", whole=True)
    assert pseudo.document_number("Sztornózott számla (sztornó: VSz-2026/00105)") == \
        f"Sztornózott számla (sztornó: {one})"
    assert pseudo.document_number("Normál számla") == "Normál számla"
    assert pseudo.document_number("46209", whole=True) is None                    # not a document number


def test_items_keep_one_pseudonym(pseudo):
    assert pseudo.item_code("VSR 1/4") == pseudo.item_code("VSR 1/4 ") != pseudo.item_code("VSR 1/8")
    assert pseudo.item_name("VSR 1/4").split()[1] == pseudo.item_code("VSR 1/4").split()[1]


def test_special_items_keep_their_code():
    """dbt recognises special lines (the advance deduction, deprecated service items) by their item
    code, so every item_code rule must keep exactly the codes dbt/seeds/special_item.csv names: in
    every source the same, or an item kept in one and hashed in another would no longer join."""
    with SPECIAL_ITEMS.open(encoding="utf-8") as f:
        codes = {row["item_code"] for row in csv.DictReader(f)}
    rules = [(source, field) for source, field in (("vegszamla_sorok", "Cikkszám"), ("cikk_export", "product_id"),
                                                   ("cikk_export", "productlinks/productlink/productlink_id"))]
    for source, field in rules:
        rule = load_contract(source).sensitive_rule(field)
        assert rule["rule"] == "item_code" and set(rule["with"]["keep"]) == codes, (source, field)


def test_item_factors(pseudo):
    """An item's factors are the same wherever it appears; the quantity factor keeps prices exact."""
    assert pseudo.quantity_factor("VSR 1/4") == pseudo.quantity_factor(" VSR 1/4 ")
    assert {pseudo.quantity_factor(f"X{n}") for n in range(200)} == {1, 2, 4, 5}
    assert pseudo.list_factor("VSR 1/4") >= 1 > pseudo.factor("01001") > pseudo.cost_factor("VSR 1/4")


def test_internal_ids_are_a_permutation(pseudo):
    """Every id gets another of the same length that does not start with 0, so ids stay unique also
    as numbers (with a leading zero, 0457 would equal the pseudonym of 457)."""
    ids = [str(n) for n in range(1, 20000)]
    fakes = [pseudo.internal_id(i, "primary_id") for i in ids]
    assert len({int(f) for f in fakes}) == len(ids)
    assert all(len(f) == len(i) and f.isdigit() and not f.startswith("0") for i, f in zip(ids, fakes))
    padded = [f"{n:04d}" for n in range(10000)]                 # text ids with leading zeros: still distinct
    assert len({pseudo.internal_id(i, "primary_id") for i in padded}) == len(padded)
