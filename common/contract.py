"""Source contracts (sources/<source_id>.yml) as Python objects."""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import yaml

from common.settings import LOCAL_TZ, SOURCES_DIR

# ── Config ──────────────────────────────────────────────────────────────
TS_FORMAT = "%Y_%m_%d_%H_%M_%S"
KIND_MARKERS = {                    # file kind → marker before {ts} in the file name
    "full": "_full",                # complete state of a delta source
    "backfill": "_backfill",        # one-time file filling a gap the regular export leaves
}
TABLE_ROOT, TABLE_RECORD = "rows", "row"   # how spreadsheet rows are held when walked like XML
RAW_STORAGE = ("rows", "content")   # rows: every record of every file; content: see sql/018_content_storage.sql
PLACEHOLDERS = {
    "{kind}": r"(?P<kind>" + "|".join(KIND_MARKERS.values()) + r")?",
    "{ts}": r"(?P<ts>\d{4}_\d{2}_\d{2}_\d{2}_\d{2}_\d{2})",
    "{from}": r"(?P<from>\d{8})",
    "{to}": r"(?P<to>\d{8})",
}
# ────────────────────────────────────────────────────────────────────────


class ContractError(ValueError):
    """The contract is missing, invalid, or does not fit the file."""


@dataclass(frozen=True)
class FileInfo:
    """What the file name says about one input file."""
    kind: str                       # scheduled | full | backfill | range
    exported_at: datetime | None
    range_from: date | None
    range_to: date | None


@dataclass
class Contract:
    source_id: str
    data: dict
    path: Path
    _fields: set[str] = field(init=False, repr=False)
    _containers: set[str] = field(init=False, repr=False)
    _sensitive: dict[str, dict] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._fields = {f["name"] for f in (self.data.get("fields") or [])}
        containers: set[str] = set()
        for name in self._fields:
            parts = name.split("/")
            for i in range(1, len(parts)):
                containers.add("/".join(parts[:i]))
        for name in self.xml_lists:
            containers.add(name)
        self._containers = containers
        self._sensitive = {}
        for entry in self.sensitive:                  # the first entry of a field counts, as before
            self._sensitive.setdefault(entry["field"], entry)

    # ── basic properties ──
    @property
    def file_pattern(self) -> str:
        return self.data["file_pattern"]

    @property
    def primary_key(self) -> list[str]:
        return list(self.data["keys"]["primary"])

    @property
    def sequence_field(self) -> str | None:
        """A document-number field whose numbers run without gaps within each series (keys.sequence)."""
        return (self.data.get("keys") or {}).get("sequence")

    @property
    def format(self) -> str:
        return self.data.get("format") or "xml"

    @property
    def load_type(self) -> str | None:
        return self.data.get("load_type")

    @property
    def raw_storage(self) -> str:
        """rows (default): one raw row per record per file. content: every record of every file in
        raw.<source_id>_observation (key and content hash), each distinct content once in raw.<source_id>."""
        storage = self.data.get("raw_storage") or RAW_STORAGE[0]
        if storage not in RAW_STORAGE:
            raise ContractError(f"{self.source_id}: raw_storage must be one of {', '.join(RAW_STORAGE)}.")
        return storage

    @property
    def xml_root(self) -> str:
        return (self.data.get("xml") or {}).get("root") or TABLE_ROOT

    @property
    def xml_record_path(self) -> list[str]:
        """The tags from the root down to one record: [partner], or [products, product] when the
        records sit inside a container (xml.record: products/product)."""
        return str((self.data.get("xml") or {}).get("record") or TABLE_RECORD).split("/")

    @property
    def xml_record(self) -> str:
        return self.xml_record_path[-1]

    @property
    def xml_empty(self) -> list[str]:
        """Elements under the root, beside the records, that must be empty (e.g. an unused list)."""
        return list((self.data.get("xml") or {}).get("empty") or [])

    @property
    def lookups(self) -> list[dict]:
        """Fields a rule needs that this file lacks, taken from another source's file of the same
        period (e.g. the partner of an invoice line, from the invoice header file)."""
        return list(self.data.get("lookups") or [])

    @property
    def xml_lists(self) -> list[str]:
        xml = self.data.get("xml") or {}
        return list(xml.get("lists") or [])

    @property
    def fields(self) -> set[str]:
        return set(self._fields)

    @property
    def sensitive(self) -> list[dict]:
        return list(self.data.get("sensitive") or [])

    @property
    def dropped(self) -> list[str]:
        return list(self.data.get("dropped") or [])

    # ── path questions ──
    def is_dropped(self, path: str) -> bool:
        """True if the path or one of its ancestors matches a `dropped` entry."""
        parts = path.split("/")
        for i in range(1, len(parts) + 1):
            prefix = "/".join(parts[:i])
            if any(fnmatch.fnmatchcase(prefix, pat) for pat in self.dropped):
                return True
        return False

    def is_known(self, path: str) -> bool:
        """True if the contract lists this path as a field or as a container of fields."""
        return path in self._fields or path in self._containers

    def is_container(self, path: str) -> bool:
        return path in self._containers

    def sensitive_rule(self, path: str) -> dict | None:
        return self._sensitive.get(path)

    # ── file names ──
    def file_regex(self) -> re.Pattern[str]:
        pattern = self.file_pattern.replace("_{ts}", "{kind}_{ts}", 1)
        pieces = re.split(r"(\{kind\}|\{ts\}|\{from\}|\{to\})", pattern)
        regex = "".join(PLACEHOLDERS.get(p, re.escape(p)) for p in pieces)
        return re.compile(f"^{regex}$")

    def parse_file_name(self, name: str) -> FileInfo | None:
        m = self.file_regex().match(name)
        if not m:
            return None
        groups = m.groupdict()
        exported_at = None
        if groups.get("ts"):
            exported_at = datetime.strptime(groups["ts"], TS_FORMAT).replace(tzinfo=LOCAL_TZ)
        if groups.get("from"):
            return FileInfo(
                kind="range",
                exported_at=exported_at,
                range_from=datetime.strptime(groups["from"], "%Y%m%d").date(),
                range_to=datetime.strptime(groups["to"], "%Y%m%d").date(),
            )
        marker = groups.get("kind")
        kind = next((k for k, m in KIND_MARKERS.items() if m == marker), "scheduled")
        return FileInfo(kind=kind, exported_at=exported_at, range_from=None, range_to=None)

    def build_file_name(self, exported_at: datetime, kind: str = "scheduled") -> str:
        """Output name for a {ts} pattern, e.g. partner_export_full_2026_10_06_14_30_00.xml."""
        if "{ts}" not in self.file_pattern:
            raise ContractError(f"{self.source_id}: file_pattern has no {{ts}}; name the file by hand.")
        if kind != "scheduled" and kind not in KIND_MARKERS:
            raise ContractError(f"Unknown file kind {kind!r}; known: scheduled, {', '.join(KIND_MARKERS)}.")
        stamp = exported_at.strftime(TS_FORMAT)
        name = self.file_pattern.replace("{ts}", stamp)
        marker = KIND_MARKERS.get(kind, "")
        return name.replace("_" + stamp, marker + "_" + stamp, 1) if marker else name


def load_contract(source_id: str, sources_dir: Path = SOURCES_DIR) -> Contract:
    path = sources_dir / f"{source_id}.yml"
    if not path.exists():
        raise ContractError(f"No contract for {source_id!r}: {path} does not exist.")
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict) or data.get("source_id") != source_id:
        raise ContractError(f"{path}: source_id must be {source_id!r}.")
    return Contract(source_id=source_id, data=data, path=path)
