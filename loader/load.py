"""Load one source's files from data/inbox into raw.<source_id>.

Accepts the source's own file name (e.g. partner_export.xml, export time =
the file's modification time) and the file_pattern names (e.g.
partner_export_full_<ts>.xml). For every such file, oldest first:
  1. skip it if a file with the same checksum was loaded before;
  2. convert every record (an XML element or a spreadsheet row, see common/records.py) to
     JSON and check keys (present, unique in the file);
  3. write the rows and the meta.source_file row in ONE transaction (file_kind full for every
     file of a load_type full source, and for a delta source's file named _full_: the complete
     state, in which a missing record has ended);
  4. move the file to archive/ under its {ts} name — or, on any error, to
     rejected/ with a reason.
The loader does not depend on the anonymiser. If an anonymiser or generator
report exists for the file, its provenance and key fingerprint are recorded;
otherwise the file counts as coming straight from the source.
Raw is append-only: every row of every file is stored. Which rows are new
versions is decided later, in core. A source with raw_storage: content (cikk_export) stores
every record of every file as a small observation (key and content hash) and each distinct
content once (sql/018_content_storage.sql); meta.source_file.stored_count says how many rows a
file added to its raw table.

Usage (from the repo root, with the venv active):
  python -m loader.load partner_export
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from common.contract import Contract, ContractError, FileInfo, load_contract
from common.settings import LOCAL_TZ, DataPaths, data_paths
from common.records import read_records
from common.xmlrecords import file_sha256, payload_hash
from tools.migrate import migrate

# ── Config ──────────────────────────────────────────────────────────────
SOURCE_PROVENANCE = "source"                       # no report: straight from the source system
ALLOWED_PROVENANCE = {"anonymised", "synthetic"}   # what a report may declare
INSERT_ROW = """
    insert into {table} (file_id, record_key, payload, payload_hash, exported_at)
    values (%s, %s, %s, %s, %s)
"""
INSERT_CONTENT = INSERT_ROW + " on conflict (record_key, payload_hash) do nothing"
INSERT_OBSERVATION = """
    insert into {table} (file_id, record_key, payload_hash, exported_at)
    values (%s, %s, %s, %s)
"""
OBSERVATION_SUFFIX = "_observation"            # raw_storage content: raw.<source_id>_observation
FULL_KIND = "full"                             # file_kind of a complete file (every file of a full source)
MSG_NO_TABLE = "raw.{source} does not exist. Add sql/0xx_raw_{source}.sql (copy 010_raw_partner_export.sql)."
MSG_NO_OBSERVATIONS = ("raw.{table} does not exist, but {source} has raw_storage: content. Add it "
                       "(see sql/018_content_storage.sql).")
INSERT_FILE = """
    insert into meta.source_file (run_id, source_id, file_name, file_sha256, file_kind, exported_at,
                                  range_from, range_to, record_count, stored_count, provenance,
                                  key_fingerprint, unknown_fields)
    values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    returning file_id
"""
COUNT_STORED = "select count(*) from {table} where file_id = %s"
SET_STORED = "update meta.source_file set stored_count = %s where file_id = %s"
MSG_LOADED = "loaded    {name}  ({rows} rows{drift})"
MSG_SKIPPED = "skipped   {name}  (already loaded as file_id {file_id})"
MSG_REJECTED = "REJECTED  {name}  → {reason}"
MSG_NONE = "nothing to load for {source} in {inbox}"
MSG_SUMMARY = "run {run_id}: {loaded} loaded, {skipped} skipped, {rejected} rejected, {rows} rows"
# ────────────────────────────────────────────────────────────────────────


class Reject(Exception):
    """This file cannot be loaded; the message is the reason."""


@dataclass
class Outcome:
    loaded: int = 0
    skipped: int = 0
    rejected: int = 0
    rows: int = 0


def identify(contract: Contract, path: Path) -> FileInfo | None:
    """What the inbox file is: a file_pattern name, or the source's own plain file_name."""
    info = contract.parse_file_name(path.name)
    if info is not None:
        return info
    if path.name == contract.data.get("file_name") and "{ts}" in contract.file_pattern:
        exported_at = datetime.fromtimestamp(path.stat().st_mtime, tz=LOCAL_TZ)
        return FileInfo(kind="scheduled", exported_at=exported_at, range_from=None, range_to=None)
    return None


def candidate_files(contract: Contract, inbox: Path) -> list[tuple[Path, FileInfo]]:
    found = []
    for path in inbox.iterdir():
        if path.is_file():
            info = identify(contract, path)
            if info is not None:
                found.append((path, info))
    found.sort(key=_order)                            # oldest export first
    return found


def _order(item: tuple[Path, FileInfo]) -> tuple[float, str]:
    path, info = item
    if info.exported_at is not None:
        return info.exported_at.timestamp(), path.name
    if info.range_to is not None:
        return datetime.combine(info.range_to, time.max, tzinfo=LOCAL_TZ).timestamp(), path.name
    return 0.0, path.name


def read_provenance(path: Path, paths: DataPaths) -> tuple[str, str | None]:
    """(provenance, key fingerprint). Optional: without a report the file came from the source."""
    report_path = paths.reports / f"{path.name}.json"
    if not report_path.exists():
        return SOURCE_PROVENANCE, None
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if report.get("provenance") not in ALLOWED_PROVENANCE or report.get("output_file") != path.name:
        raise Reject(f"report {report_path.name} exists but does not describe this file")
    return report["provenance"], report.get("key_fingerprint")


def parse_file(path: Path, contract: Contract) -> tuple[list[tuple[str, dict, str]], list[str]]:
    """Rows as (record_key, payload, payload_hash), plus the unknown fields seen.

    An empty file is refused, except for an append source: a period without records (e.g. a
    holiday's invoices) is a valid file, and loading it records that the period is covered.
    """
    rows, unknown, seen = [], set(), set()
    try:
        for n, (key, payload, drift) in enumerate(read_records(path, contract), start=1):
            if key is None:
                raise Reject(f"record #{n} has no {contract.primary_key}")
            if key in seen:
                raise Reject(f"key {key} appears twice in the file")
            seen.add(key)
            unknown.update(drift)
            rows.append((key, payload, payload_hash(payload)))
    except ET.ParseError as exc:
        raise Reject(f"not valid XML: {exc}") from None
    except ContractError as exc:
        raise Reject(str(exc)) from None
    if not rows and contract.load_type != "append":
        raise Reject("the file contains no records")
    return rows, sorted(unknown)


def archive_name(path: Path, info: FileInfo, contract: Contract) -> str:
    """Plain source names get their {ts}, so archived files never overwrite each other."""
    if contract.parse_file_name(path.name) is not None:
        return path.name
    return contract.build_file_name(info.exported_at)


def load_file(conn: psycopg.Connection, run_id: int, path: Path, info: FileInfo,
              contract: Contract, paths: DataPaths) -> tuple[int, list[str]]:
    sha = file_sha256(path)
    existing = conn.execute("select file_id from meta.source_file where file_sha256 = %s", (sha,)).fetchone()
    if existing:
        return -existing[0], []                       # negative = already loaded
    provenance, key_fingerprint = read_provenance(path, paths)
    rows, unknown = parse_file(path, contract)
    # range files carry no {ts}: their export time is the file's modification time
    exported_at = info.exported_at or datetime.fromtimestamp(path.stat().st_mtime, tz=LOCAL_TZ)
    kind = FULL_KIND if info.kind == "scheduled" and contract.load_type == "full" else info.kind
    table = sql.Identifier("raw", contract.source_id)
    with conn.transaction():
        file_id = conn.execute(INSERT_FILE, (
            run_id, contract.source_id, archive_name(path, info, contract), sha, kind, exported_at,
            info.range_from, info.range_to, len(rows), len(rows), provenance, key_fingerprint, unknown,
        )).fetchone()[0]
        content = contract.raw_storage == "content"
        with conn.cursor() as cur:
            cur.executemany(
                sql.SQL(INSERT_CONTENT if content else INSERT_ROW).format(table=table),
                [(file_id, key, Jsonb(payload), h, exported_at) for key, payload, h in rows],
            )
            if content:
                cur.executemany(
                    sql.SQL(INSERT_OBSERVATION).format(
                        table=sql.Identifier("raw", contract.source_id + OBSERVATION_SUFFIX)),
                    [(file_id, key, h, exported_at) for key, _, h in rows],
                )
                stored = cur.execute(sql.SQL(COUNT_STORED).format(table=table), (file_id,)).fetchone()[0]
                cur.execute(SET_STORED, (stored, file_id))
    return len(rows), unknown


def move(path: Path, target_dir: Path, name: str | None = None) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / (name or path.name)
    n = 1
    while target.exists():                           # never overwrite an archived file
        target = target_dir / f"{target.stem}__{n}{target.suffix}"
        n += 1
    shutil.move(str(path), target)
    return target


def run(source_id: str, conn: psycopg.Connection, paths: DataPaths, echo: bool = True) -> Outcome:
    contract = load_contract(source_id)
    migrate(conn, echo=echo)
    if conn.execute("select to_regclass(%s)", (f"raw.{source_id}",)).fetchone()[0] is None:
        raise ContractError(MSG_NO_TABLE.format(source=source_id))
    observations = source_id + OBSERVATION_SUFFIX
    if contract.raw_storage == "content" and \
            conn.execute("select to_regclass(%s)", (f"raw.{observations}",)).fetchone()[0] is None:
        raise ContractError(MSG_NO_OBSERVATIONS.format(table=observations, source=source_id))
    out = Outcome()
    run_id = conn.execute(
        "insert into meta.pipeline_run (component, source_id) values ('loader', %s) returning run_id",
        (source_id,),
    ).fetchone()[0]
    files = candidate_files(contract, paths.inbox)
    if not files and echo:
        print(MSG_NONE.format(source=source_id, inbox=paths.inbox))
    status, message = "ok", None
    try:
        for path, info in files:
            try:
                result, unknown = load_file(conn, run_id, path, info, contract, paths)
            except Reject as exc:
                out.rejected += 1
                target = move(path, paths.rejected)
                target.with_name(target.name + ".reason.txt").write_text(str(exc) + "\n", encoding="utf-8")
                if echo:
                    print(MSG_REJECTED.format(name=path.name, reason=exc))
                continue
            if result < 0:
                out.skipped += 1
                move(path, paths.archive / source_id / "duplicates")
                if echo:
                    print(MSG_SKIPPED.format(name=path.name, file_id=-result))
                continue
            out.loaded += 1
            out.rows += result
            when = info.exported_at or info.range_to
            move(path, paths.archive / source_id / (when.strftime("%Y") if when else "unknown"),
                 archive_name(path, info, contract))
            if echo:
                drift = f", unknown fields: {', '.join(unknown)}" if unknown else ""
                print(MSG_LOADED.format(name=path.name, rows=result, drift=drift))
    except Exception as exc:                          # unexpected: record it, then re-raise
        status, message = "failed", f"{type(exc).__name__}: {exc}"
        raise
    finally:
        conn.execute(
            """update meta.pipeline_run
                  set finished_at = now(), status = %s, message = %s, files_loaded = %s,
                      files_skipped = %s, files_rejected = %s, rows_loaded = %s
                where run_id = %s""",
            (status, message, out.loaded, out.skipped, out.rejected, out.rows, run_id),
        )
        if echo:
            print(MSG_SUMMARY.format(run_id=run_id, loaded=out.loaded, skipped=out.skipped,
                                     rejected=out.rejected, rows=out.rows))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Load inbox files of one source into raw.")
    ap.add_argument("source_id", help="contract name, e.g. partner_export")
    args = ap.parse_args(argv)
    try:
        with psycopg.connect("", autocommit=True) as conn:   # connection settings from PG* in .env
            outcome = run(args.source_id, conn, data_paths())
    except (ContractError, psycopg.OperationalError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 1 if outcome.rejected else 0


if __name__ == "__main__":
    sys.exit(main())
