"""Contracts parse, pass the checker, and name files correctly."""
from __future__ import annotations

from datetime import datetime

from common.contract import KIND_MARKERS, load_contract
from common.settings import LOCAL_TZ
from tools import check_contracts


def test_all_contracts_pass_the_checker():
    assert check_contracts.main() == 0


def test_file_names():
    c = load_contract("partner_export")
    info = c.parse_file_name("partner_export_2026_10_06_14_30_00.xml")
    assert info.kind == "scheduled"
    assert info.exported_at == datetime(2026, 10, 6, 14, 30, tzinfo=LOCAL_TZ)
    assert c.parse_file_name("partner_export_full_2026_10_06_14_30_00.xml").kind == "full"
    assert c.parse_file_name("partner_export_backfill_2026_10_06_14_30_00.xml").kind == "backfill"
    assert c.parse_file_name("partner_export_other_2026_10_06_14_30_00.xml") is None
    assert c.parse_file_name("partner_export.xml") is None
    assert c.parse_file_name("partner_export_2026_10_06.xml") is None
    assert c.parse_file_name("cikk_export_2026_10_06_14_30_00.xml") is None


def test_build_file_name():
    c = load_contract("partner_export")
    when = datetime(2026, 10, 6, 14, 30, 5, tzinfo=LOCAL_TZ)
    assert c.build_file_name(when) == "partner_export_2026_10_06_14_30_05.xml"
    for kind in KIND_MARKERS:                                   # every kind round-trips through its name
        name = c.build_file_name(when, kind)
        assert c.parse_file_name(name).kind == kind and c.parse_file_name(name).exported_at == when


def test_nested_records():
    """cikk_export's items sit in <products>; the top-level <categories> must stay empty."""
    c = load_contract("cikk_export")
    assert c.xml_record_path == ["products", "product"] and c.xml_record == "product"
    assert c.xml_empty == ["categories"]
    assert c.is_known("prices/price/net_price") and c.is_known("extradatas") and not c.is_known("extradatas/extradata")
    assert c.is_dropped("size_width") and c.is_dropped("image")
    assert c.parse_file_name("cikk_export_full_2026_10_27_06_00_00.xml").kind == "full"
    assert load_contract("partner_export").xml_record_path == ["partner"]


def test_dropped_and_known_paths():
    c = load_contract("partner_export")
    assert c.is_dropped("products/product/net_price")
    assert c.is_dropped("partneraddresses/partneraddress/public_place_number")
    assert not c.is_dropped("partneraddresses/partneraddress/street")
    assert c.is_known("partneraddresses") and c.is_known("partneraddresses/partneraddress")
    assert c.is_known("partnergroups")
    assert not c.is_known("bank_account")
