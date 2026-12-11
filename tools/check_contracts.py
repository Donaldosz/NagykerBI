"""Check every source contract in sources/ for structure and consistency.

Errors make the command fail (exit code 1); warnings and TODOs do not.

Usage:  python -m tools.check_contracts
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

from common.contract import RAW_STORAGE
from common.settings import SOURCES_DIR

try:                                    # the anonymiser is a uni-phase tool; production may not have it
    from anonymiser.anonymise import NOT_FIELD_OPTIONS, OTHER_CURRENCIES, PRICE_FACTORS, RULE_OPTIONS
except ImportError:
    RULE_OPTIONS, NOT_FIELD_OPTIONS, OTHER_CURRENCIES, PRICE_FACTORS = None, set(), "other", ("list", "cost")

# ── Config ──────────────────────────────────────────────────────────────
REQUIRED = ["source_id", "description", "system", "export_method", "how_to_export", "file_name",
            "file_pattern", "format", "encoding", "grain", "load_type", "window", "full_load",
            "keys", "sensitive", "dropped", "open_questions", "fields"]
ENUMS = {
    "system": {"actual", "webshop", "ga4", "mnb"},
    "export_method": {"scheduled", "manual"},
    "format": {"xml", "csv", "xlsx"},
    "load_type": {"full", "delta", "append"},
}
CATEGORIES = {"personal", "company", "commercial", "supplier", "free_text"}
FIELD_TYPES = {"text", "integer", "decimal", "date", "timestamp", "boolean"}
MSG_KEEP_DIFFERS = ("item_code keep lists differ ({where}): an item kept in one source and hashed in another "
                    "would no longer join. Make every list the same.")
# ────────────────────────────────────────────────────────────────────────


def find_todos(node, path: str = "") -> list[str]:
    if isinstance(node, dict):
        return [t for k, v in node.items() for t in find_todos(v, f"{path}.{k}" if path else str(k))]
    if isinstance(node, list):
        return [t for i, v in enumerate(node) for t in find_todos(v, f"{path}[{i}]")]
    return [path] if isinstance(node, str) and node.strip().startswith("TODO") else []


def check_line_total(fld: str, opts: dict, known_sources: set[str]) -> list[str]:
    """line_total: the lines source exists; decimals is a number, or per currency with a currency field;
    check_slack, if given, is a whole number from 0."""
    errors = []
    if opts.get("lines") not in known_sources:
        errors.append(f"sensitive {fld}: line_total lines {opts.get('lines')!r} is not a known source")
    slack = opts.get("check_slack", 0)
    if not (isinstance(slack, int) and not isinstance(slack, bool) and slack >= 0):
        errors.append(f"sensitive {fld}: line_total check_slack must be a whole number from 0")
    decimals = opts.get("decimals")
    if isinstance(decimals, dict):
        if not opts.get("currency"):
            errors.append(f"sensitive {fld}: decimals per currency needs the option currency (the currency field)")
        if OTHER_CURRENCIES not in decimals:
            errors.append(f"sensitive {fld}: decimals per currency needs an {OTHER_CURRENCIES!r} entry")
        values = list(decimals.values())
    else:
        values = [decimals]
    if not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in values):
        errors.append(f"sensitive {fld}: decimals must be whole numbers from 0")
    return errors


def check_item_price(fld: str, opts: dict, names: set[str]) -> list[str]:
    """item_price: factor is list, cost, or {field, list, cost} with a field beside the price."""
    factor = opts.get("factor")
    if isinstance(factor, dict):
        errors = []
        parent = fld.rsplit("/", 1)[0] if "/" in fld else ""
        if factor.get("field") not in names and f"{parent}/{factor.get('field')}" not in names:
            errors.append(f"sensitive {fld}: item_price factor field {factor.get('field')!r} is not a field")
        if set(factor) - {"field", *PRICE_FACTORS} or not any(factor.get(k) for k in PRICE_FACTORS):
            errors.append(f"sensitive {fld}: item_price factor needs field and lists of values under {list(PRICE_FACTORS)}")
        return errors
    if factor not in PRICE_FACTORS:
        return [f"sensitive {fld}: item_price factor must be one of {list(PRICE_FACTORS)} or a mapping"]
    return []


def check_csv(opts: dict, names: set[str], dropped: set[str]) -> list[str]:
    """csv: every column once, each a field or dropped, and every field a column; a one-character
    delimiter; a trailer pattern that allows nothing after the last delimiter (the anonymised copy
    writes nothing there)."""
    errors = []
    columns = opts.get("columns") or []
    if not isinstance(columns, list) or not columns:
        return ["format csv: csv.columns must list the field names in file order"]
    if len(set(columns)) != len(columns):
        errors.append("format csv: a name appears twice in csv.columns")
    if set(columns) - names - dropped:
        errors.append(f"format csv: columns neither in fields nor dropped: {sorted(set(columns) - names - dropped)}")
    if names - set(columns):
        errors.append(f"format csv: fields that are not in csv.columns: {sorted(names - set(columns))}")
    if len(str(opts.get("delimiter", ";"))) != 1:
        errors.append("format csv: csv.delimiter must be one character")
    try:
        if not re.fullmatch(str(opts.get("trailer") or ""), ""):
            errors.append("format csv: csv.trailer must also allow nothing after the last delimiter")
    except re.error as exc:
        errors.append(f"format csv: csv.trailer is not a regular expression ({exc})")
    return errors


def item_keep_lists(path: Path) -> dict[str, list[str]]:
    """field → the keep list of every item_code rule in one contract (for the cross-contract check)."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {f"{path.stem}.{e.get('field')}": sorted(str(v) for v in (e.get("with") or {}).get("keep") or [])
            for e in data.get("sensitive") or [] if e.get("rule") == "item_code"}


def check(path: Path, known_sources: set[str]) -> tuple[list[str], list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        return [f"not valid YAML: {exc}"], [], []
    if not isinstance(data, dict):
        return ["not a mapping"], [], []

    for key in REQUIRED:
        if key not in data:
            errors.append(f"missing key: {key}")
    if data.get("source_id") != path.stem:
        errors.append(f"source_id must equal the file name ({path.stem})")
    for key, allowed in ENUMS.items():
        value = data.get(key)
        if value not in allowed and value != "TODO":
            errors.append(f"{key}: {value!r} is not one of {sorted(allowed)}")

    pattern = str(data.get("file_pattern") or "")
    if not pattern.startswith(path.stem):
        errors.append("file_pattern must start with the source_id")
    if "{ts}" not in pattern and not ("{from}" in pattern and "{to}" in pattern):
        errors.append("file_pattern needs {ts} or {from} and {to}")

    if data.get("raw_storage", RAW_STORAGE[0]) not in RAW_STORAGE:
        errors.append(f"raw_storage: {data.get('raw_storage')!r} is not one of {list(RAW_STORAGE)}")
    load_type = data.get("load_type")
    if load_type == "full" and (data.get("window") or data.get("full_load")):
        warnings.append("load_type full: window and full_load should be null")
    if load_type in ("delta", "append") and not data.get("window"):
        errors.append(f"load_type {load_type}: window must say which records one file contains")

    keys = data.get("keys") or {}
    primary = keys.get("primary") or []
    if not primary and not keys.get("generated"):
        errors.append("keys: neither a primary key nor a generated key")
    for ref in keys.get("references") or []:
        target = str(ref.get("to") or "")
        if "." not in target:
            errors.append(f"reference {ref.get('field')}: `to` must be <source_id>.<field>")
        elif target.split(".")[0] not in known_sources:
            warnings.append(f"reference {ref.get('field')} → {target}: no contract for that source yet")

    for lookup in data.get("lookups") or []:
        if not lookup.get("field") or not lookup.get("from") or not lookup.get("via"):
            errors.append(f"lookup {lookup!r}: needs field, from and via")
        elif lookup["from"] not in known_sources:
            errors.append(f"lookup {lookup['field']}: no contract for source {lookup['from']!r}")

    fields = data.get("fields") or []
    names = set()
    for f in fields:
        if not isinstance(f, dict) or "name" not in f:
            errors.append(f"field entry without a name: {f!r}")
            continue
        names.add(f["name"])
        if f.get("type") not in FIELD_TYPES:
            errors.append(f"field {f['name']}: type {f.get('type')!r} is not one of {sorted(FIELD_TYPES)}")

    lookup_names = {lookup.get("field") for lookup in data.get("lookups") or []}
    for entry in data.get("sensitive") or []:
        fld, rule = entry.get("field"), entry.get("rule")
        if entry.get("category") not in CATEGORIES:
            errors.append(f"sensitive {fld}: category {entry.get('category')!r} is not one of {sorted(CATEGORIES)}")
        if fields and fld not in names:
            errors.append(f"sensitive {fld}: not listed in fields")
        if fields and RULE_OPTIONS is not None:
            if rule not in RULE_OPTIONS:
                errors.append(f"sensitive {fld}: rule {rule!r} is not one of {sorted(RULE_OPTIONS)}")
            else:
                missing = RULE_OPTIONS[rule] - set((entry.get("with") or {}).keys())
                if missing:
                    errors.append(f"sensitive {fld}: rule {rule} needs with: {sorted(missing)}")
                if rule == "line_total":
                    errors.extend(check_line_total(fld, entry.get("with") or {}, known_sources))
                if rule == "item_price":
                    errors.extend(check_item_price(fld, entry.get("with") or {}, names))
                for name, opt in (entry.get("with") or {}).items():
                    if name in NOT_FIELD_OPTIONS:
                        continue
                    parent = fld.rsplit("/", 1)[0] if "/" in fld else ""
                    if opt not in names and f"{parent}/{opt}" not in names and opt not in lookup_names:
                        warnings.append(f"sensitive {fld}: option {opt!r} is not a field")

    if fields:
        for k in primary:
            if k not in names:
                errors.append(f"primary key {k} not listed in fields")
        sequence = keys.get("sequence")
        if sequence and sequence not in names:
            errors.append(f"keys.sequence {sequence} not listed in fields")
        if sequence and data.get("format") not in ("xlsx", "csv"):
            errors.append("keys.sequence: the anonymiser checks it in xlsx and csv files only")
        if data.get("format") == "xml":
            xml = data.get("xml") or {}
            if not xml.get("root") or not xml.get("record"):
                errors.append("format xml: the xml block needs root and record")
            if not isinstance(xml.get("empty") or [], list):
                errors.append("format xml: xml.empty must be a list of element names")
        if data.get("format") == "xlsx":
            header_row = (data.get("xlsx") or {}).get("header_row", 1)
            if not isinstance(header_row, int) or header_row < 1:
                errors.append("format xlsx: xlsx.header_row must be a row number (1 = first row)")
        if data.get("format") == "csv":
            errors.extend(check_csv(data.get("csv") or {}, names, set(data.get("dropped") or [])))
        for lookup in data.get("lookups") or []:
            if lookup.get("via") and lookup["via"] not in names:
                errors.append(f"lookup {lookup.get('field')}: via {lookup['via']!r} is not a field")
    else:
        warnings.append("phase 1 only: no fields yet")

    return errors, warnings, find_todos(data)


def main(sources_dir: Path = SOURCES_DIR) -> int:
    contracts = sorted(p for p in sources_dir.glob("*.yml") if not p.name.startswith("_"))
    known = {p.stem for p in contracts}
    failed = 0
    keep_lists: dict[str, list[str]] = {}
    for path in contracts:
        errors, warnings, todos = check(path, known)
        status = "ERROR" if errors else "ok"
        print(f"{status:5}  {path.name}")
        for e in errors:
            print(f"       error:   {e}")
        for w in warnings:
            print(f"       warning: {w}")
        if todos:
            print(f"       TODO:    {', '.join(todos)}")
        failed += bool(errors)
        try:
            keep_lists.update(item_keep_lists(path))
        except yaml.YAMLError:
            pass                                  # reported above
    if len({tuple(v) for v in keep_lists.values()}) > 1:
        print(f"ERROR  across contracts\n       error:   {MSG_KEEP_DIFFERS.format(where=', '.join(sorted(keep_lists)))}")
        failed += 1
    print(f"\n{len(contracts)} contracts, {failed} with errors")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
