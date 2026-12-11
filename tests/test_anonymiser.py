"""Anonymiser behaviour on the invented partner_export fixture."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

import pytest

from anonymiser.anonymise import AnonymiserError, anonymise_file
from anonymiser.pseudonyms import Pseudonymiser, ascii_slug, legal_form, normalise
from common.contract import load_contract
from common.settings import data_paths
from common.xmlrecords import leaf_text, walk
from tests.conftest import FACTOR_MAX, FACTOR_MIN, FIXTURE, OTHER_KEY, TEST_KEY

SOURCE = "partner_export"


def run(real_file: Path, pseudo: Pseudonymiser, full: bool = True):
    paths = data_paths()
    return anonymise_file(SOURCE, real_file, paths.inbox, paths.reports, pseudo, full=full)


FIXTURE_CODES = [p.findtext("partner_id") for p in ET.parse(FIXTURE).getroot().findall("partner")]
FAKE = {code: Pseudonymiser(TEST_KEY, FACTOR_MIN, FACTOR_MAX).partner_code(code) for code in FIXTURE_CODES}
REAL = {Pseudonymiser(key, FACTOR_MIN, FACTOR_MAX).partner_code(code): code
        for key in (TEST_KEY, OTHER_KEY) for code in FIXTURE_CODES}


def partners(path: Path) -> dict[str, ET.Element]:
    """The partners of a file by their real code. An anonymised file has pseudonymised codes (in
    the real file, the fixture, they are real)."""
    anonymised = path.name != "partner_export.xml"
    root = ET.parse(path).getroot()
    return {REAL[code] if anonymised else code: p
            for p in root.findall("partner") for code in [p.findtext("partner_id")]}


def real_sensitive_values(path: Path) -> set[str]:
    contract = load_contract(SOURCE)
    values = set()
    for rec in ET.parse(path).getroot().findall("partner"):
        for p, el, _ in walk(rec):
            entry = contract.sensitive_rule(p)
            text = leaf_text(el)
            if entry and text and entry["rule"] not in ("amount_factor", "address_name"):
                values.add(normalise(text))
    return values


# ── determinism and keys ──

def test_same_input_same_output(real_file, pseudo, data_dir, tmp_path, monkeypatch):
    out1, _, _ = run(real_file, pseudo)
    first = out1.read_bytes()
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data2"))
    out2, _, _ = run(real_file, pseudo)
    assert out2.read_bytes() == first


def test_other_key_other_pseudonyms(real_file, pseudo, data_dir, tmp_path, monkeypatch):
    out1, _, _ = run(real_file, pseudo)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data2"))
    out2, _, _ = run(real_file, Pseudonymiser(OTHER_KEY, FACTOR_MIN, FACTOR_MAX))
    a = partners(out1)["01001"].findtext("vatnumber")
    b = partners(out2)["01001"].findtext("vatnumber")
    assert a != b


# ── nothing real survives ──

def test_no_real_value_survives(real_file, pseudo, data_dir):
    out, _, _ = run(real_file, pseudo)
    text = normalise(out.read_text(encoding="utf-8"))
    for value in real_sensitive_values(real_file):
        assert value not in text, f"real value survived: {value}"


def test_dropped_elements_are_gone(real_file, pseudo, data_dir):
    out, _, report = run(real_file, pseudo)
    xml = out.read_text(encoding="utf-8")
    for tag in ("<Webpage", "<products", "<product>", "<public_place_", "<net_price"):
        assert tag not in xml
    for contact in ET.parse(out).getroot().iter("partnercontact"):
        assert contact.find("street") is None
    assert report["dropped"]["product"] == 1 and report["dropped"]["products"] == 1


def test_kept_fields_unchanged(real_file, pseudo, data_dir):
    out, _, _ = run(real_file, pseudo)
    before, after = partners(real_file), partners(out)
    assert before.keys() == after.keys()
    for pid in before:
        for path in ("partnerid", "zipcode", "city", "partnergroup_name", "credit_limit", "currency", "price_id"):
            assert before[pid].findtext(path) == after[pid].findtext(path)
        for tag in ("partneraddress", "partnercontact"):
            assert len(before[pid].findall(f".//{tag}")) == len(after[pid].findall(f".//{tag}"))
    a_before = before["01001"].find("partneraddresses/partneraddress")
    a_after = after["01001"].find("partneraddresses/partneraddress")
    for path in ("zipcode", "city", "county", "country", "address_type_name"):
        assert a_before.findtext(path) == a_after.findtext(path)
    assert after["01001"].find("partnercontacts/partnercontact").findtext("position") == "pénzügy"


# ── individual rules ──

def test_company_names(real_file, pseudo, data_dir):
    after = partners(run(real_file, pseudo)[0])
    assert after["01001"].findtext("name") == f"Partner {FAKE['01001']} Kft."   # the code pseudonymised too
    assert after["02002"].findtext("name") == f"Partner {FAKE['02002']} GmbH"
    assert after["00003"].findtext("name") == f"Partner {FAKE['00003']}"        # private person: no legal form


def test_address_names(real_file, pseudo, data_dir):
    after = partners(run(real_file, pseudo)[0])
    names = [a.findtext("address_name") for a in after["01001"].iter("partneraddress")]
    assert names == [f"Partner {FAKE['01001']} Kft.", "Cím 7002"]


def test_emails(real_file, pseudo, data_dir):
    after = partners(run(real_file, pseudo)[0])
    p1 = after["01001"]
    assert p1.findtext("email") == f"partner{FAKE['01001']}@example.com"
    emails1 = [a.findtext("email1") for a in p1.iter("partneraddress")]
    assert emails1[0] == f"partner{FAKE['01001']}@example.com"         # same as the central email
    assert re.fullmatch(rf"partner{FAKE['01001']}\.[0-9a-f]{{4}}@example\.com", emails1[1])
    for c in p1.iter("partnercontact"):
        surname, first = c.findtext("contact_name").split(" ")
        local = c.findtext("email").split("@")[0]
        assert c.findtext("email").endswith("@example.com")
        assert local.startswith(f"{ascii_slug(surname)}.{ascii_slug(first)}.")   # matches the fake name


def test_vat_numbers(real_file, pseudo, data_dir):
    after = partners(run(real_file, pseudo)[0])
    hu = after["01001"].findtext("vatnumber")
    m = re.fullmatch(r"(\d{8})-2-03", hu)
    assert m, hu
    core = m[1]
    assert sum(w * int(d) for w, d in zip((9, 7, 3, 1, 9, 7, 3, 1), core)) % 10 == 0
    foreign = after["02002"].findtext("vatnumber")
    assert re.fullmatch(r"ATU\d{8}", foreign) and foreign != "ATU12345678"


def test_phones_keep_format(real_file, pseudo, data_dir):
    after = partners(run(real_file, pseudo)[0])
    mobiles = [c.findtext("mobil") for c in after["01001"].iter("partnercontact")]
    assert all(re.fullmatch(r"(30|20)/000-\d{4}", m) for m in mobiles), mobiles
    assert re.fullmatch(r"06-0-00\d-\d{4}", after["00003"].find(".//tel1").text)
    assert re.fullmatch(r"\+43 000 \d{7}", after["02002"].find(".//mobil").text)


def test_person_names_are_synthetic(real_file, pseudo, data_dir):
    from anonymiser.pseudonyms import FIRST_NAMES, SURNAMES
    after = partners(run(real_file, pseudo)[0])
    for c in after["01001"].iter("partnercontact"):
        surname, first = c.findtext("contact_name").split(" ")
        assert surname in SURNAMES and first in FIRST_NAMES


def test_amount_scaled_within_range(real_file, pseudo, data_dir):
    after = partners(run(real_file, pseudo)[0])
    scaled = Decimal(after["01001"].findtext("open_invoice_amount"))
    assert Decimal(944047) * FACTOR_MIN <= scaled < Decimal(944047) * FACTOR_MAX
    assert scaled == scaled.to_integral_value()                        # same decimals as the input


def test_description_is_replaced_as_a_whole(real_file, pseudo, data_dir):
    after = partners(run(real_file, pseudo)[0])
    assert after["01001"].findtext("description") == "Kedvezmény: X%"
    assert after["02002"].findtext("description") == "Kedvezmény: X%"
    assert after["00003"].findtext("description") is None             # no note stays no note


def test_mask_text_hides_discounts_emails_and_long_numbers(pseudo):
    real = "Kedvezmény: 5% - 30 nap, számla: konyveles@valami.invalid, tel 06-30-123-4567"
    assert pseudo.mask_text(real) == "Kedvezmény: X% - 30 nap, számla: [email], tel [szám]"

# ── the safety nets ──

def _inject(real_file: Path, old: str, new: str) -> None:
    text = real_file.read_text(encoding="utf-8")
    assert old in text
    real_file.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_unknown_element_stops_the_run(real_file, pseudo, data_dir):
    _inject(real_file, "<only_cash_payment>0", "<bank_account>11111111-22222222</bank_account><only_cash_payment>0")
    with pytest.raises(AnonymiserError, match="bank_account"):
        run(real_file, pseudo)
    assert not any(data_paths().inbox.iterdir())                      # nothing written


def test_attribute_stops_the_run(real_file, pseudo, data_dir):
    _inject(real_file, "<city>Kecskemét</city>", '<city note="x">Kecskemét</city>')
    with pytest.raises(AnonymiserError, match="attribute"):
        run(real_file, pseudo)


def test_leak_check_catches_a_copied_value(real_file, pseudo, data_dir):
    _inject(real_file, "<position>pénzügy</position>", "<position>Alfa Tesztelő Kft.</position>")
    with pytest.raises(AnonymiserError, match="Leak check failed"):
        run(real_file, pseudo)
    assert not any(data_paths().inbox.iterdir())

def test_generic_words_in_sensitive_fields_do_not_stop_the_run(real_file, pseudo, data_dir):
    # Contacts named after a department or an address type, streets holding only a city name:
    # real sensitive values, but the same words legitimately appear in kept fields.
    _inject(real_file, "<contact_name>Johanna Gruber-Testerin</contact_name>", "<contact_name>Pénzügy</contact_name>")
    _inject(real_file, "<contact_name>Ördögh Zsuzsanna</contact_name>", "<contact_name>Szállítási cím</contact_name>")
    _inject(real_file, "<street>Laxenburger Straße 200</street>", "<street>Kecskemét</street>")
    _inject(real_file, "<street>Ipartelep utca 3.</street>", "<street>Lajosmizse</street>")
    after = partners(run(real_file, pseudo)[0])
    assert after["01001"].find("partnercontacts/partnercontact").findtext("position") == "pénzügy"
    assert after["01001"].findtext("city") == "Kecskemét"
    types = [a.findtext("address_type_name") for a in after["01001"].iter("partneraddress")]
    assert types == ["Székhely", "Szállítási cím"]


def test_email_of_another_partner_in_a_kept_field_is_caught(real_file, pseudo, data_dir):
    _inject(real_file, "<position>Einkauf</position>", "<position>Einkauf, zsuzsanna.ordogh@alfa-tesztelo.invalid</position>")
    with pytest.raises(AnonymiserError, match=r"02002  partnercontacts/partnercontact/position  — contains a real "
                                              r"email \(partnercontacts/partnercontact/email of 01001\)"):
        run(real_file, pseudo)


def test_phone_in_a_kept_field_is_caught_in_any_format(real_file, pseudo, data_dir):
    _inject(real_file, "<position>pénzügy</position>", "<position>pénzügy, +36 30 123 4567</position>")
    with pytest.raises(AnonymiserError, match="01001  partnercontacts/partnercontact/position  — contains a real phone"):
        run(real_file, pseudo)

def test_report(real_file, pseudo, data_dir):
    out, report_path, _ = run(real_file, pseudo)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["output_file"] == out.name
    assert out.name.startswith("partner_export_full_")
    assert report["provenance"] == "anonymised" and report["records"] == 3
    assert report["leak_check"]["passed"] is True
    assert report["key_fingerprint"] == pseudo.key_fingerprint()
    assert "alfa" not in report_path.read_text(encoding="utf-8").casefold()


@pytest.mark.parametrize("name,form", [
    ("Alfa Tesztelő Kft.", "Kft."), ("ALFA KFT", "Kft."), ("Béta Zrt.", "Zrt."), ("Gamma Nyrt.", "Nyrt."),
    ("Delta Bt", "Bt."), ("Kovács János e.v.", "e.v."), ("Kovács János egyéni vállalkozó", "e.v."),
    ("Szelep Nonprofit Kft.", "Nonprofit Kft."), ("Beta Versuchs GmbH", "GmbH"), ("Nowak Sp. z o.o.", "Sp. z o.o."),
    ("Novák s.r.o.", "s.r.o."), ("Kecskés Tihamér Ödön", None), ("Hartmann", None),
])
def test_legal_form(name, form):
    assert legal_form(name) == form
