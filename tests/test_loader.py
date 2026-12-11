"""Loader: record conversion (always) and the full load against Postgres (when configured).

The database tests use the test_db fixture (tests/conftest.py): an EMPTY test database in
BI_TEST_DSN, never the development one. Without BI_TEST_DSN they are skipped.
"""
from __future__ import annotations

import os
import re
import shutil
import xml.etree.ElementTree as ET
from datetime import datetime

from anonymiser.anonymise import anonymise_file
from common.contract import KIND_MARKERS, load_contract
from common.settings import LOCAL_TZ, data_paths
from common.xmlrecords import payload_hash, record_to_dict
from tests.conftest import FIXTURE


# ── record conversion ──

def test_record_to_dict_shapes():
    contract = load_contract("partner_export")
    recs = ET.parse(FIXTURE).getroot().findall("partner")
    payload, unknown = record_to_dict(recs[0], contract)
    assert payload["partner_id"] == "01001"                       # text, leading zero kept
    assert payload["partnergroups"] == []                         # empty list container
    assert isinstance(payload["partneraddresses"], list) and len(payload["partneraddresses"]) == 2
    assert payload["partnercontacts"][1]["position"] is None      # <position/> → None
    assert payload["partneraddresses"][0]["city"] == "Kecskemét"           # items keep no wrapper tag
    # the fixture is a real-shaped file: dropped fields are left out, nothing is unknown
    assert payload["description"] == "Kedvezmény: 5% - 30 nap"     # kept as it is in production
    assert "products" not in payload and "Webpage" not in payload
    assert "street" not in payload["partnercontacts"][0]
    assert unknown == []

    payload3, _ = record_to_dict(recs[2], contract)
    assert payload3["partnercontacts"] == []


def test_payload_hash_ignores_key_order():
    assert payload_hash({"a": 1, "b": [1, 2]}) == payload_hash({"b": [1, 2], "a": 1})
    assert payload_hash({"a": 1}) != payload_hash({"a": 2})


# ── full load (needs BI_TEST_DSN, see test_db) ──

def test_load_end_to_end(real_file, pseudo, data_dir, test_db):
    from loader.load import run

    paths = data_paths()
    out, _, _ = anonymise_file("partner_export", real_file, paths.inbox, paths.reports, pseudo, full=True)
    keep = data_dir / "copy.xml"
    shutil.copy(out, keep)

    conn = test_db
    first = run("partner_export", conn, paths, echo=False)
    assert (first.loaded, first.rows, first.rejected) == (1, 3, 0)

    # reconciliation: records in the file = rows in raw = record_count in meta
    n_raw = conn.execute("select count(*) from raw.partner_export").fetchone()[0]
    n_meta = conn.execute("select record_count from meta.source_file").fetchone()[0]
    assert n_raw == n_meta == 3
    code = pseudo.partner_code("01001")                           # the partner code is pseudonymised too
    row = conn.execute(
        "select payload->>'name', payload->'partnergroups', exported_at is not null "
        "from raw.partner_export where record_key = %s", (code,)
    ).fetchone()
    assert row == (f"Partner {code} Kft.", [], True)
    kind, prov, unknown = conn.execute(
        "select file_kind, provenance, unknown_fields from meta.source_file").fetchone()
    assert (kind, prov, unknown) == ("full", "anonymised", [])

    # the same file again → skipped, nothing added
    shutil.copy(keep, paths.inbox / out.name)
    second = run("partner_export", conn, paths, echo=False)
    assert (second.loaded, second.skipped) == (0, 1)
    assert conn.execute("select count(*) from raw.partner_export").fetchone()[0] == 3

    # production case: the plain name ACTUAL writes, no anonymiser report
    plain = paths.inbox / "partner_export.xml"
    plain.write_bytes(keep.read_bytes() + b"\n")              # different bytes = a new file
    os.utime(plain, (1791300000, 1791300000))                 # export time = modification time
    third = run("partner_export", conn, paths, echo=False)
    assert (third.loaded, third.rejected, third.rows) == (1, 0, 3)
    name, prov, fp = conn.execute(
        "select file_name, provenance, key_fingerprint from meta.source_file order by file_id desc limit 1"
    ).fetchone()
    assert prov == "source" and fp is None
    assert re.fullmatch(r"partner_export_\d{4}(_\d{2}){5}\.xml", name)   # archived under its {ts} name
    assert list((paths.archive / "partner_export").rglob(name))
    assert conn.execute("select count(*) from raw.partner_export").fetchone()[0] == 6

    statuses = [r[0] for r in conn.execute("select status from meta.pipeline_run order by run_id")]
    assert statuses == ["ok", "ok", "ok"]


def test_every_file_kind_is_accepted(data_dir, test_db):
    """Every kind a file name can carry must also be allowed in meta.source_file (migrations in step)."""
    from loader.load import run

    paths = data_paths()
    contract = load_contract("partner_export")
    kinds = ["scheduled", *KIND_MARKERS]
    for n, kind in enumerate(kinds):
        when = datetime(2026, 10, 1, 8, 0, n, tzinfo=LOCAL_TZ)
        name = contract.build_file_name(when, kind)
        (paths.inbox / name).write_bytes(FIXTURE.read_bytes() + b"\n" * (n + 1))   # different bytes each

    result = run("partner_export", test_db, paths, echo=False)
    assert (result.loaded, result.rejected) == (len(kinds), 0)
    assert {r[0] for r in test_db.execute("select file_kind from meta.source_file")} == set(kinds)


def test_loader_does_not_import_the_anonymiser():
    """Production runs without the anonymiser: the loader must not depend on it."""
    import ast
    from pathlib import Path

    from tests.conftest import REPO_ROOT

    for path in list((REPO_ROOT / "loader").glob("*.py")) + list((REPO_ROOT / "common").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                assert not any(n.startswith("anonymiser") for n in names), f"{path.name} imports the anonymiser"
