"""Anonymise one real export file, driven by its source contract.

Runs on the company side. Reads the real file (which must live outside
the repository) and writes the anonymised copy into data/inbox under the
contract's file_pattern, plus a provenance report into data/reports.

It blocks by default: an element or attribute that the contract lists
neither in `fields` nor in `dropped` stops the run, so a new field in an
ERP update cannot leave unnoticed. Before anything is written, a leak
check looks for real identifying values in the fields that pass through
unchanged (see Anonymiser._leak_check).

Spreadsheet exports (xlsx) and headerless CSV exports go through the same rules: each row is walked
like an XML record whose fields are the column headers (for a CSV, the contract's csv.columns). A file whose rules need a field it lacks (an invoice line
has no partner code) takes it from the file named in the contract's `lookups`, which must lie
next to it with the same period in its name. The same holds for a `line_total` rule: an invoice
total is recomputed from the invoice's anonymised lines in the lines file of the same period,
rounded the way the ERP rounds, so the anonymised totals and lines agree exactly as the real ones do.

Identifiers printed on documents (partner codes, invoice numbers) are replaced by others of the same
shape, item codes and names by "Cikk <hash>" / "Termék <hash>": the same in every file and source,
never shared by two records, so every key and join still works. Error messages name records by
their real keys, which is what is needed to find them in ACTUAL.

Numbers are hidden by secret factors that are the same in every file (see anonymiser/pseudonyms.py):
a partner's amounts by the partner's factor, an item's list and purchase prices by the item's list
and cost factors, and every quantity of an item by the item's quantity factor, with its unit prices
divided by the same. Every amount, sum and rounding of the real data therefore still holds.

Usage (from the repo root, with the venv active):
  python -m anonymiser.anonymise partner_export "C:\\exports\\partner_export.xml" --full
  python -m anonymiser.anonymise vegszamlak "C:\\exports\\vegszamlak_20261013-20261019.xlsx"
  python -m anonymiser.anonymise vegszamla_sorok "C:\\exports\\vegszamla_sorok_20261013-20261019.xlsx"
  python -m anonymiser.anonymise cikk_export "C:\\temp\\log\\cikk_export_2026_10_27_06_00_00.xml" --full
  python -m anonymiser.anonymise cikkcsoportok "C:\\exports\\cikkcsoportok.xlsx"
  python -m anonymiser.anonymise keszlet_export "C:\\temp\\log\\keszlet_export_2026_11_18_18_00_00.csv"
"""
from __future__ import annotations

import argparse
import json
from decimal import ROUND_HALF_UP, Decimal
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Iterator

from anonymiser.pseudonyms import DOCUMENT_NUMBER_RE, EMAIL_RE, NUMBER_RE, Pseudonymiser, normalise, plain
from common.contract import Contract, ContractError, load_contract
from common.csvrecords import read_csv, write_csv
from common.settings import (LOCAL_TZ, REPO_ROOT, SettingsError, anon_cost_factor_range, anon_factor_range,
                             anon_key, anon_list_factor_range, data_paths)
from common.tabular import Table, read_table, row_key, write_table
from common.xmlrecords import check_structure, child, leaf_text, read_tree, record_key, records, walk

# ── Config ──────────────────────────────────────────────────────────────
LEAK_MIN_VALUE = 3          # shorter real values are ignored (leak check and pseudonym collisions)
LEAK_MIN_OWN = 8            # a real company name this long must not appear inside a kept field of its own record
LEAK_DIGITS = 8             # phone numbers are compared on their last 8 digits, tax numbers on their first 8
LEAK_MAX_LINES = 200        # record lines printed when the check fails; the summary counts all of them
TOTALS_MAX_LINES = 50       # records printed when real totals do not match their lines; the message counts all
SEQUENCE_MAX_LINES = 50     # gaps printed by the numbering check; the report counts all
MAX_SALT = 50               # attempts to avoid a pseudonym that equals a real value
RULE_OPTIONS = {            # every rule and the `with:` options it needs
    "company_name": {"id"},
    "partner_email": {"id"},
    "secondary_email": {"id", "same_as"},
    "address_name": {"id", "same_as"},
    "vat_number": set(),
    "street": set(),
    "person_name": set(),
    "person_email": set(),
    "phone": set(),
    "amount_factor": {"per"},
    "amount_exact": {"per"},                               # optional: item
    "unit_price": {"price", "per"},                        # optional: item
    "line_total": {"lines", "sum", "via", "decimals"},     # optional: currency, rate
    "quantity": {"item"},
    "per_unit": {"item"},
    "item_price": {"item", "factor"},
    "address_line": {"same_as"},
    "mask_text": set(),
    "placeholder": set(),
    "label": set(),
    "blank": set(),
    "partner_code": set(),
    "document_number": set(),                              # optional: whole
    "item_code": set(),                                    # optional: keep
    "item_name": {"code"},
    "supplier": set(),
    "supplier_item": set(),
    "internal_id": set(),
    "category_name": set(),                                # optional: keep
    "category_path": {"name", "separator"},
}
NOT_FIELD_OPTIONS = {"lines", "sum", "decimals", "keep", "whole",   # option values that are not a field of this file
                     "factor", "separator", "check_slack"}
OTHER_CURRENCIES = "other"  # the `decimals` entry of line_total for every currency not listed
PRICE_FACTORS = ("list", "cost")   # item_price: which of the item's factors a price gets
LEAK_CHECKED_RULES = {"company_name", "partner_email", "secondary_email", "vat_number",
                      "street", "person_name", "person_email", "phone", "supplier"}
LEAK_ANYWHERE = {           # rules whose real values must not appear in ANY record, and how they are compared
    "company_name": "name",                                     # a field equal to the name
    "supplier": "name",
    "partner_email": "email", "secondary_email": "email", "person_email": "email",   # the address inside a field
    "phone": "phone",                                           # the number inside a field, any formatting
    "vat_number": "vat",                                        # the 8-digit core inside a field
}
LEAK_OWN_RULES = {"company_name"}   # rules whose real values must not appear inside a kept field of the same record
SALTED_RULES = {"vat_number", "street", "person_name", "person_email", "phone"}
# "<name> - <country code> <postal code> <city>, <street>": an address in one field (e.g. Cím (hová))
ADDRESS_LINE_RE = re.compile(r"(?P<name>.+) - (?P<country>[A-Z]{2}) (?P<postcode>\S+) (?P<city>[^,]+), (?P<street>.+)",
                             re.DOTALL)
UNRECOGNISED_ADDRESS = "address_line: unrecognised format"   # counted in the report under rules_applied

MSG_UNKNOWN = ("Unknown element <{path}> in record {key}. Add it to `fields` (and to `sensitive` or "
               "`dropped` if needed) in sources/{source}.yml, then run again.")
MSG_ATTRIBUTE = ("Unexpected attribute {path}@{attr} in record {key}. The contract has no way to "
                 "describe attributes yet — tell the developer.")
MSG_NO_KEY = "A <{record}> without {key} (record #{n}). Every record needs its key."
MSG_NO_OPTION = "Rule {rule} on {path} needs the value of {name!r}, which is empty in record {key}."
MSG_LEAK = ("Leak check failed — nothing was written. {count} field(s) still contain a real value.\n"
            "By field:\n{summary}\n"
            "By record (key, field, reason; values are not printed):\n{hits}{more}\n"
            "Usually someone typed an identifier into a free-text field (e.g. an email into a note): fix it "
            "in the source, or mark the field sensitive or dropped in the contract.")
LEAK_REASONS = {
    "own": "contains this record's real {src}",
    "name": "equals a real company name ({src} of {key})",
    "email": "contains a real email ({src} of {key})",
    "phone": "contains a real phone number ({src} of {key})",
    "vat": "contains a real tax number ({src} of {key})",
}
MSG_INSIDE_REPO = ("{path} is inside the repository. Real exports must stay outside it "
                   "(the repo is pushed to git).")
MSG_EXISTS = "{path} already exists; not overwriting."
MSG_LOOKUP_NAME = ("{name}: {source} takes {field} from {other}, which needs a period in the file name "
                   "({pattern}).")
MSG_LOOKUP_FILE = ("{name} needs {other_name} next to it: {source} takes {field} from {other} of the same "
                   "period. Export both for the same period and put them in the same folder.")
MSG_LOOKUP_MISSING = "{other_name} has no {via} {value} (needed by record {key} of {name})."
MSG_NO_LINES = ("{other_name} has no lines with {via} {value} (needed by record {key} of {name}). Export both "
                "files for the same period at the same time.")
MSG_DECIMALS = "Rule line_total on {path}: `decimals` has no entry for currency {currency!r} and no {other!r} entry."
MSG_DOCUMENT = ("{path} of record {key} is not one document number like VSz-2026/00101, which the contract "
                "expects (rule document_number, whole: true). Tell the developer; nothing was written.")
MSG_PRICE_KIND = ("{path} of record {key}: {field} {value!r} is in neither the list nor the cost values of rule "
                  "item_price (sources/{source}.yml). A new price column: decide whether it is a selling or a "
                  "purchase price, add it there, then run again.")
MSG_TOTALS = ("Nothing was written: in {count} record(s) of {name} a total does not equal the sum of its lines "
              "in {other_name}, rounded as the ERP rounds it. The anonymised file would hide this, because "
              "its totals are recomputed from the lines. A line is missing or extra in one of the two "
              "files: export both for the same period again.\n"
              "Record, field (amounts are not printed):\n{hits}{more}")
MSG_SEQUENCE_GAP = "Warning: {name}: {field} {series}: {missing} number(s) missing between {before} and {after}."
MSG_SEQUENCE_START = ("Warning: {name}: {field} {series}: the file covers 1 January, so the series should start "
                      "at 1, but it starts at {first} ({missing} number(s) missing).")
MSG_SEQUENCE_MORE = "Warning: {name}: … and {more} more gap(s), counted in the report."
MSG_SEQUENCE_UNRECOGNISED = ("Warning: {name}: {count} value(s) of {field} are not one document number like "
                             "VSz-2026/00101; their numbering was not checked.")
MSG_DONE = ("{records} records anonymised → {output}\n"
            "report → {report}\n"
            "key fingerprint {fp}, leak check passed ({checked} values)")
# ────────────────────────────────────────────────────────────────────────


class AnonymiserError(RuntimeError):
    pass


@dataclass
class Stats:
    records: int = 0
    rules: Counter = field(default_factory=Counter)
    dropped: Counter = field(default_factory=Counter)
    collisions_resolved: int = 0


@dataclass
class _Ctx:
    record: ET.Element
    parent: ET.Element
    path: str
    key: str


class Anonymiser:
    def __init__(self, contract: Contract, pseudo: Pseudonymiser,
                 extra: dict[str, dict[str, str]] | None = None,
                 totals: dict[tuple[str, str], dict[str, Decimal]] | None = None):
        self.c = contract
        self.p = pseudo
        self.extra = extra or {}                  # record key → fields taken from another file (lookups)
        self.totals = totals or {}                # (lines source, field) → `via` value → sum of anonymised lines
        self.stats = Stats()
        self.real_values: set[str] = set()                                # for pseudonym collisions
        self.anywhere: dict[tuple[str, str], tuple[str, str]] = {}         # (kind, token) → (path, record key)

    # ── public ──
    def run(self, tree: ET.ElementTree) -> ET.ElementTree:
        root = tree.getroot()
        self._check_attributes(root, root.tag, "-")
        check_structure(root, self.c)
        recs = records(tree, self.c)
        self._collect_real_values(recs)
        real_keys = [record_key(rec, self.c) or "?" for rec in recs]      # keys may be pseudonymised below
        per_record_real: list[dict[str, str]] = []
        for n, rec in enumerate(recs, start=1):
            per_record_real.append(self._record_real_values(rec))
            self._process(rec, n)
        self._leak_check(recs, per_record_real, real_keys)
        self.stats.records = len(recs)
        return tree

    def field_value(self, rec: ET.Element, name: str, key: str) -> str | None:
        """The anonymised value of a record-level field (the real one if it is not sensitive)."""
        el = child(rec, name)
        real = leaf_text(el) if el is not None else None
        entry = self.c.sensitive_rule(name)
        if real is None or entry is None:
            return real
        return self._apply(entry, real, _Ctx(record=rec, parent=rec, path=name, key=key), {})

    # ── pass 1: every real sensitive value in the file ──
    def _real_fields(self, rec: ET.Element) -> Iterator[tuple[str, str, str]]:
        """(path, rule, real text) of every sensitive field of one record that the leak check knows."""
        for path, el, _ in walk(rec):
            entry = self.c.sensitive_rule(path)
            if entry and entry["rule"] in LEAK_CHECKED_RULES and not self.c.is_dropped(path):
                text = leaf_text(el)
                if text and len(normalise(text)) >= LEAK_MIN_VALUE:
                    yield path, entry["rule"], text

    def _record_real_values(self, rec: ET.Element) -> dict[str, str]:
        """Normalised real value → the field it came from, for one record."""
        values: dict[str, str] = {}
        for path, rule, text in self._real_fields(rec):
            if rule in LEAK_OWN_RULES:
                values.setdefault(normalise(text), path)
        return values

    def _collect_real_values(self, recs: list[ET.Element]) -> None:
        for rec in recs:
            key = record_key(rec, self.c) or "?"
            for path, rule, text in self._real_fields(rec):
                self.real_values.add(normalise(text))
                kind = LEAK_ANYWHERE.get(rule)
                if kind:
                    for token in _tokens(kind, text):
                        self.anywhere.setdefault((kind, token), (path, key))

    # ── pass 2: transform one record ──
    def _process(self, rec: ET.Element, n: int) -> None:
        key = record_key(rec, self.c)
        if key is None:
            raise AnonymiserError(MSG_NO_KEY.format(record=self.c.xml_record, key=self.c.primary_key, n=n))
        self._check_attributes(rec, self.c.xml_record, key)

        removed: set[int] = set()            # ids of elements removed together with an ancestor
        to_remove: list[tuple[ET.Element, ET.Element]] = []
        replacements: list[tuple[ET.Element, str]] = []
        memo: dict[str, str] = {}

        for path, el, parent in walk(rec):
            if id(parent) in removed:
                removed.add(id(el))
                continue
            if self.c.is_dropped(path):
                to_remove.append((parent, el))
                removed.add(id(el))
                self.stats.dropped[path] += 1
                continue
            if not self.c.is_known(path):
                raise AnonymiserError(MSG_UNKNOWN.format(path=path, key=key, source=self.c.source_id))
            self._check_attributes(el, path, key)
            entry = self.c.sensitive_rule(path)
            if entry is None:
                continue
            real = leaf_text(el)
            if real is None:
                continue                      # empty stays empty
            ctx = _Ctx(record=rec, parent=parent, path=path, key=key)
            replacements.append((el, self._apply(entry, real, ctx, memo)))
            self.stats.rules[entry["rule"]] += 1

        for el, new in replacements:          # applied after the walk: rules saw only real values
            el.text = new
        for parent, el in to_remove:
            parent.remove(el)

    def _check_attributes(self, el: ET.Element, path: str, key: str) -> None:
        if el.attrib:
            attr = next(iter(el.attrib))
            raise AnonymiserError(MSG_ATTRIBUTE.format(path=path, attr=attr, key=key))

    # ── rules ──
    def _lookup(self, name: str, ctx: _Ctx) -> str | None:
        """Value of `name`: a sibling of the current field first, then the record root, then the
        values the record's lookups brought from another file."""
        for scope in (ctx.parent, ctx.record):
            el = child(scope, name)
            if el is not None:
                return leaf_text(el)
        return self.extra.get(ctx.key, {}).get(name)

    def _need(self, name: str, entry: dict, ctx: _Ctx) -> str:
        value = self._lookup(name, ctx)
        if value is None:
            raise AnonymiserError(MSG_NO_OPTION.format(rule=entry["rule"], path=ctx.path, name=name, key=ctx.key))
        return value.strip()

    def _rule_for(self, name: str, ctx: _Ctx) -> dict:
        """The rule of the field an option names, found where _lookup finds its value: beside the
        current field first, then at the record root."""
        parent = ctx.path.rsplit("/", 1)[0] if "/" in ctx.path else ""
        for path in ([f"{parent}/{name}"] if parent else []) + [name]:
            rule = self.c.sensitive_rule(path)
            if rule:
                return rule
        return {}

    def _kept(self, code_field: str, ctx: _Ctx) -> set[str]:
        """The item codes the item_code rule of `code_field` keeps (special items such as Előleg)."""
        rule = self._rule_for(code_field, ctx)
        if rule.get("rule") != "item_code":
            return set()
        return {str(v) for v in (rule.get("with") or {}).get("keep") or []}

    def _quantity_factor(self, item_field: str, ctx: _Ctx) -> int:
        """The quantity factor of the record's item; 1 for a kept code or a line without an item."""
        code = (self._lookup(item_field, ctx) or "").strip()
        return 1 if not code or code in self._kept(item_field, ctx) else self.p.quantity_factor(code)

    def _price_factor(self, entry: dict, opts: dict, ctx: _Ctx) -> Decimal:
        """The item's list or cost factor, as `factor` says: a kind, or a field whose value decides it."""
        item = self._need(opts["item"], entry, ctx)
        kind = opts["factor"]
        if isinstance(kind, dict):
            value = self._need(kind["field"], entry, ctx)
            kind = next((k for k in PRICE_FACTORS if value in {str(v) for v in kind.get(k) or []}), None)
            if kind is None:
                raise AnonymiserError(MSG_PRICE_KIND.format(path=ctx.path, key=ctx.key, field=opts["factor"]["field"],
                                                            value=value, source=self.c.source_id))
        if kind not in PRICE_FACTORS:
            raise ContractError(f"Rule item_price on {ctx.path}: factor must be list, cost or a mapping "
                                f"(sources/{self.c.source_id}.yml).")
        return self.p.list_factor(item) if kind == "list" else self.p.cost_factor(item)

    def _id(self, name: str, entry: dict, ctx: _Ctx) -> str:
        """An identifier a pseudonym is built from ("Partner <id>"): its own pseudonym when the
        contract pseudonymises it as a partner code, else its value."""
        value = self._need(name, entry, ctx)
        rule = self.c.sensitive_rule(name)
        return self.p.partner_code(value) if rule and rule["rule"] == "partner_code" else value

    def _pseudonym_of(self, name: str, ctx: _Ctx, memo: dict[str, str]) -> str | None:
        """The pseudonym a record-level field gets (for same_as), computed from its real value."""
        if name in memo:
            return memo[name]
        entry = self.c.sensitive_rule(name)
        el = child(ctx.record, name)
        real = leaf_text(el) if el is not None else None
        if entry is None or real is None:
            return None
        root_ctx = _Ctx(record=ctx.record, parent=ctx.record, path=name, key=ctx.key)
        memo[name] = self._apply(entry, real, root_ctx, memo)
        return memo[name]

    def _apply(self, entry: dict, real: str, ctx: _Ctx, memo: dict[str, str]) -> str:
        rule = entry["rule"]
        opts = entry.get("with") or {}
        p = self.p

        if rule == "company_name":
            result = p.company_name(real, self._id(opts["id"], entry, ctx))
            memo.setdefault(ctx.path, result)
            return result
        if rule == "partner_email":
            return p.partner_email(self._id(opts["id"], entry, ctx))
        if rule == "secondary_email":
            return p.secondary_email(real, self._id(opts["id"], entry, ctx), self._lookup(opts["same_as"], ctx))
        if rule == "partner_code":
            return p.partner_code(real)
        if rule == "document_number":
            result = p.document_number(real, whole=bool(opts.get("whole")))
            if result is None:
                raise AnonymiserError(MSG_DOCUMENT.format(path=ctx.path, key=ctx.key))
            return result
        if rule == "item_code":
            return real if real.strip() in {str(v) for v in opts.get("keep") or []} else p.item_code(real)
        if rule == "item_name":                # named after the item's code; a line without one, after itself
            code = (self._lookup(opts["code"], ctx) or "").strip()
            return real if code in self._kept(opts["code"], ctx) else p.item_name(code or real)
        if rule == "supplier":
            return p.supplier(real)
        if rule == "supplier_item":
            return p.supplier_item(real)
        if rule == "internal_id":
            return p.internal_id(real, ctx.path.rsplit("/", 1)[-1])
        if rule == "category_name":
            return real if real.strip() in {str(v) for v in opts.get("keep") or []} else p.category_name(real)
        if rule == "category_path":            # each name as the `name` field's rule hides it
            name_opts = self._rule_for(opts["name"], ctx).get("with") or {}
            keep = {str(v) for v in name_opts.get("keep") or []}
            return opts["separator"].join(part if part.strip() in keep else p.category_name(part)
                                          for part in real.split(opts["separator"]))
        if rule == "quantity":                 # a decimal comma stays one (CSV exports), so the copy reads like the real file
            value = p.scaled(real, Decimal(self._quantity_factor(opts["item"], ctx)))
            return value.replace(".", ",") if "," in real else value
        if rule == "per_unit":                 # per unit of the item, so quantity × value stays real
            return p.scaled(real, Decimal(1) / self._quantity_factor(opts["item"], ctx))
        if rule == "item_price":               # a price of 0 stays 0, also on a line without an item
            if not (self._lookup(opts["item"], ctx) or "").strip() and is_zero(real):
                return real
            return p.scaled(real, self._price_factor(entry, opts, ctx) / self._quantity_factor(opts["item"], ctx))
        if rule == "address_name":
            same_real = self._lookup(opts["same_as"], ctx)
            same_pseudo = self._pseudonym_of(opts["same_as"], ctx, memo)
            return p.address_name(real, same_real, same_pseudo, self._lookup(opts["id"], ctx))
        if rule == "amount_factor":
            return p.amount(real, self._need(opts["per"], entry, ctx))
        if rule == "amount_exact":             # a unit price (with `item`) is also ÷ the item's quantity factor
            divisor = self._quantity_factor(opts["item"], ctx) if opts.get("item") else 1
            return p.amount_exact(real, self._need(opts["per"], entry, ctx), divisor)
        if rule == "unit_price":            # the anonymised price actually charged, so no discount survives
            divisor = self._quantity_factor(opts["item"], ctx) if opts.get("item") else 1
            return p.amount_exact(self._need(opts["price"], entry, ctx), self._need(opts["per"], entry, ctx), divisor)
        if rule == "line_total":
            return self._line_total(entry, opts, ctx)
        if rule == "address_line":
            return self._address_line(real, opts["same_as"], ctx, memo)
        if rule == "mask_text":
            return p.mask_text(real)
        if rule == "placeholder":
            return p.placeholder(real)
        if rule == "label":
            return p.label(real, ctx.path)
        if rule == "blank":
            return ""
        if rule == "person_email" and opts.get("name"):
            name_real = self._lookup(opts["name"], ctx)
            fake_name = self._salted("person_name", name_real, ctx) if name_real else None
            return self._salted(rule, real, ctx, fake_name=fake_name)
        if rule in SALTED_RULES:
            return self._salted(rule, real, ctx)
        raise ContractError(f"Unknown rule {rule!r} on {ctx.path} in sources/{self.c.source_id}.yml")

    def _line_total(self, entry: dict, opts: dict, ctx: _Ctx) -> str:
        """The record's total computed from its anonymised lines, as the ERP computes the real one."""
        via = self._need(opts["via"], entry, ctx)
        lines_sum = self.totals[(opts["lines"], opts["sum"])][via]      # every key was checked in line_totals
        return plain(rounded_total(lines_sum, opts, lambda name: self._need(name, entry, ctx), ctx.path))

    def _address_line(self, real: str, same_as: str, ctx: _Ctx, memo: dict[str, str]) -> str:
        """Name and street pseudonymised, country, postal code and city kept. The name becomes the
        pseudonym of `same_as` when it equals it (shipped to the partner itself), else "Cím <hash>"."""
        m = ADDRESS_LINE_RE.fullmatch(real.strip())
        if not m:
            self.stats.rules[UNRECOGNISED_ADDRESS] += 1
            return self.p.address_name(real, None, None, None)          # nothing of the real value survives
        name = self.p.address_name(m["name"], self._lookup(same_as, ctx), self._pseudonym_of(same_as, ctx, memo), None)
        street = self._salted("street", m["street"], ctx)
        return f"{name} - {m['country']} {m['postcode']} {m['city']}, {street}"

    def _salted(self, rule: str, real: str, ctx: _Ctx, **kwargs) -> str:
        """Generate a pseudonym, retrying with a new salt while it equals any real value in the file."""
        generate = getattr(self.p, rule)
        for salt in range(MAX_SALT):
            result = generate(real, salt=salt, **kwargs)
            if normalise(result) not in self.real_values:
                if salt:
                    self.stats.collisions_resolved += 1
                return result
        raise AnonymiserError(f"Could not find a {rule} pseudonym distinct from real values ({ctx.path}, {ctx.key}).")

    # ── leak check ──
    def _leak_check(self, recs: list[ET.Element], per_record_real: list[dict[str, str]],
                    real_keys: list[str]) -> None:
        """Look for real identifiers in the fields that pass through unchanged.

        The allowlist decides which fields pass by what they are FOR; this check looks at what
        people actually typed into them. Sensitive fields are skipped: their rule replaced or
        masked them. A kept field must not contain
          - a real email, phone or tax number of any record (phones compared on the last 8
            digits, tax numbers on the 8-digit core, so the formatting does not matter);
          - a real company name: of any record as the whole field, or of its own record
            anywhere inside it (>= LEAK_MIN_OWN characters).
        Person names and streets are not checked: in this data they are often generic words
        ("Pénzügy" as a contact name, "Budapest" as a street) that also appear in kept fields
        (position, address type, city, county) without revealing anything.
        """
        hits: list[tuple[str, str, str, str]] = []           # key, path, kind, reason
        for rec, own, key in zip(recs, per_record_real, real_keys):
            long_own = {v: src for v, src in own.items() if len(v) >= LEAK_MIN_OWN}
            for path, el, _ in walk(rec):
                entry = self.c.sensitive_rule(path)
                if entry:
                    continue                                  # sensitive: replaced or masked by its rule
                text = leaf_text(el)
                if text is None:
                    continue
                t = normalise(text)
                for value, src in long_own.items():
                    if value in t:
                        hits.append((key, path, "own", LEAK_REASONS["own"].format(src=src)))
                for kind in ("name", "email", "phone", "vat"):
                    for token in _tokens(kind, text):
                        found = self.anywhere.get((kind, token))
                        if found:
                            hits.append((key, path, kind, LEAK_REASONS[kind].format(src=found[0], key=found[1])))
        if hits:
            by_field = Counter((path, kind) for _, path, kind, _ in hits)
            summary = "\n".join(f"  {n:>6} × {path}  ({kind})" for (path, kind), n in by_field.most_common())
            lines = "\n".join(f"  {key}  {path}  — {reason}" for key, path, _, reason in hits[:LEAK_MAX_LINES])
            more = f"\n  … and {len(hits) - LEAK_MAX_LINES} more" if len(hits) > LEAK_MAX_LINES else ""
            raise AnonymiserError(MSG_LEAK.format(count=len(hits), summary=summary, hits=lines, more=more))


def _tokens(kind: str, text: str) -> set[str]:
    """The comparable pieces of a value: the whole name, each email, or 8 digits of each number."""
    t = normalise(text)
    if kind == "name":
        return {t}
    if kind == "email":
        return set(EMAIL_RE.findall(t))
    numbers = [re.sub(r"\D", "", m) for m in NUMBER_RE.findall(t)]
    numbers = [d for d in numbers if len(d) >= LEAK_DIGITS]
    if kind == "phone":
        return {d[-LEAK_DIGITS:] for d in numbers}            # last 8: same with or without +36 / 06
    return {d[:LEAK_DIGITS] for d in numbers}                 # vat: the core, with or without -2-13


def is_zero(text: str) -> bool:
    """True for a number written as zero (0, 0.0000, -0)."""
    return as_decimal(text) == 0


def as_decimal(text: str | None) -> Decimal:
    """A number as written in an export (decimal comma, spaces); empty is 0."""
    return Decimal(text.strip().replace(" ", "").replace(",", ".")) if text and text.strip() else Decimal(0)


def rounded_total(lines_sum: Decimal, opts: dict, value_of, path: str) -> Decimal:
    """Rule line_total's computation, which is how the ERP computes a header total from its lines: the
    lines' sum (× `rate`), rounded half away from zero to the `decimals` of the record's currency.
    value_of(name) gives a field of the record."""
    value = lines_sum
    if opts.get("rate"):
        value *= as_decimal(value_of(opts["rate"]))
    decimals = opts["decimals"]
    if isinstance(decimals, dict):
        currency = value_of(opts["currency"])
        decimals = decimals.get(currency, decimals.get(OTHER_CURRENCIES))
        if decimals is None:
            raise ContractError(MSG_DECIMALS.format(path=path, currency=currency, other=OTHER_CURRENCIES))
    return value.quantize(Decimal(1).scaleb(-int(decimals)), rounding=ROUND_HALF_UP)


# ── file level ──────────────────────────────────────────────────────────

def anonymise_file(source_id: str, input_path: Path, output_dir: Path, report_dir: Path,
                   pseudo: Pseudonymiser, full: bool = False, ts: datetime | None = None) -> tuple[Path, Path, dict]:
    contract = load_contract(source_id)
    info = contract.parse_file_name(input_path.name)
    if info is not None:                               # already named by the pattern
        out_name = input_path.name
    else:
        exported_at = ts or datetime.fromtimestamp(input_path.stat().st_mtime, tz=LOCAL_TZ)
        out_name = contract.build_file_name(exported_at, "full" if full else "scheduled")
    out_path = output_dir / out_name
    report_path = report_dir / f"{out_name}.json"
    for p in (out_path, report_path):
        if p.exists():
            raise AnonymiserError(MSG_EXISTS.format(path=p))

    checks: dict = {}
    if contract.format in ("xlsx", "csv"):
        table, anonymiser, checks = anonymise_table(contract, input_path, pseudo)   # raises before anything is written
        if contract.format == "xlsx":
            write_table(out_path, table)
        else:
            write_csv(out_path, table, contract)
    else:
        tree = read_tree(input_path, contract)
        anonymiser = Anonymiser(contract, pseudo)
        anonymiser.run(tree)                              # raises before anything is written
        ET.indent(tree, space="  ")
        tree.write(out_path, encoding="utf-8", xml_declaration=True)

    s = anonymiser.stats
    report = {
        "source_id": source_id,
        "provenance": "anonymised",
        "output_file": out_name,
        "input_file": input_path.name,
        "anonymised_at": datetime.now(tz=LOCAL_TZ).isoformat(timespec="seconds"),
        "key_fingerprint": pseudo.key_fingerprint(),
        "records": s.records,
        "rules_applied": dict(sorted(s.rules.items())),
        "dropped": dict(sorted(s.dropped.items())),
        "collisions_resolved": s.collisions_resolved,
        "leak_check": {"passed": True, "real_values_checked": len(anonymiser.real_values)},
        **checks,
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path, report_path, report


def anonymise_table(contract: Contract, input_path: Path,
                    pseudo: Pseudonymiser) -> tuple[Table, Anonymiser, dict]:
    """Anonymise a spreadsheet or a headerless CSV: every row is walked as <row><header>value</header>…</row>,
    so the same rules, allowlist and leak check apply as for XML. Dropped columns are left out of a
    spreadsheet; a CSV keeps every column in its place (no header names them), a dropped one empty.
    The real data is checked first (numbering: warnings; totals against lines: stops the run), because
    anonymising hides what these checks look at. Also returns their report sections."""
    table = read_table(input_path, contract) if contract.format == "xlsx" else read_csv(input_path, contract)
    checks: dict = {}
    if contract.sequence_field:
        checks["sequence_check"] = sequence_check(contract, input_path, table)
    totals, checked = line_totals(contract, input_path, table, pseudo)
    if checked:
        checks["line_total_check"] = checked
    root = _as_records(contract, table)
    anonymiser = Anonymiser(contract, pseudo, lookup_values(contract, input_path, table), totals)
    anonymiser.run(ET.ElementTree(root))
    headers = table.headers if contract.format == "csv" else [h for h in table.headers if not contract.is_dropped(h)]
    rows = [{el.tag: el.text or None for el in rec} for rec in root]
    return Table(sheet=table.sheet, headers=headers, rows=rows, numeric=table.numeric), anonymiser, checks


def _as_records(contract: Contract, table: Table) -> ET.Element:
    """The table as <rows><row><header>value</header>…</row></rows>."""
    root = ET.Element(contract.xml_root)
    for row in table.rows:
        rec = ET.SubElement(root, contract.xml_record)
        for header in table.headers:
            ET.SubElement(rec, header).text = row.get(header)
    return root


def _same_period_file(contract: Contract, input_path: Path, other: Contract, field_name: str) -> Path:
    """The file of `other` for the same period as input_path, lying next to it."""
    info = contract.parse_file_name(input_path.name)
    fmt = dict(name=input_path.name, source=contract.source_id, field=field_name, other=other.source_id)
    if info is None or info.range_from is None:
        raise AnonymiserError(MSG_LOOKUP_NAME.format(pattern=contract.file_pattern, **fmt))
    other_name = (other.file_pattern.replace("{from}", f"{info.range_from:%Y%m%d}")
                  .replace("{to}", f"{info.range_to:%Y%m%d}"))
    other_path = input_path.parent / other_name
    if not other_path.exists():
        raise AnonymiserError(MSG_LOOKUP_FILE.format(other_name=other_name, **fmt))
    return other_path


def line_totals(contract: Contract, input_path: Path, table: Table,
                pseudo: Pseudonymiser) -> tuple[dict[tuple[str, str], dict[str, Decimal]], dict]:
    """For each line_total rule: `via` value → the sum of `sum` over the lines with that value in the
    lines file of the same period, each line anonymised by the lines contract's own rule (with its
    own lookups). Every record of this file must have lines, and its real totals must match its real
    lines (check_line_totals). Also returns that check's report section ({} without line_total rules)."""
    out: dict[tuple[str, str], dict[str, Decimal]] = {}
    real: dict[tuple[str, str], tuple[dict[str, Decimal], str]] = {}
    for entry in contract.sensitive:
        if entry.get("rule") != "line_total":
            continue
        opts = entry["with"]
        if (opts["lines"], opts["sum"]) in out:
            continue
        other = load_contract(opts["lines"])
        other_path = _same_period_file(contract, input_path, other, opts["sum"])
        lines = read_table(other_path, other)
        line_anonymiser = Anonymiser(other, pseudo, lookup_values(other, other_path, lines))
        sums: dict[str, Decimal] = {}
        real_sums: dict[str, Decimal] = {}
        for row, rec in zip(lines.rows, _as_records(other, lines)):
            via = (row.get(opts["via"]) or "").strip()
            value = line_anonymiser.field_value(rec, opts["sum"], row_key(row, other) or "?")
            sums[via] = sums.get(via, Decimal(0)) + as_decimal(value)
            real_sums[via] = real_sums.get(via, Decimal(0)) + as_decimal(row.get(opts["sum"]))
        for row in table.rows:
            via = (row.get(opts["via"]) or "").strip()
            if via not in sums:
                raise AnonymiserError(MSG_NO_LINES.format(other_name=other_path.name, via=opts["via"], value=via,
                                                          key=row_key(row, contract) or "?", name=input_path.name))
        out[(opts["lines"], opts["sum"])] = sums
        real[(opts["lines"], opts["sum"])] = (real_sums, other_path.name)
    return out, check_line_totals(contract, input_path, table, real)


def within_slack(actual: Decimal, expected: Decimal, slack: int) -> bool:
    """actual is expected, or up to `slack` units of expected's last decimal further from zero (the
    ERP rounds a few totals up: line_total's option check_slack)."""
    if actual == expected:
        return True
    unit = Decimal(1).scaleb(expected.as_tuple().exponent)
    return (slack > 0 and expected != 0 and (actual > 0) == (expected > 0)
            and 0 < abs(actual) - abs(expected) <= slack * unit)


def check_line_totals(contract: Contract, input_path: Path, table: Table,
                      real: dict[tuple[str, str], tuple[dict[str, Decimal], str]]) -> dict:
    """Every line_total field of every record: its real value against the same computation on its real
    lines. The anonymised totals are recomputed from the lines, so a line missing from (or extra in) the
    lines file would vanish without a trace; any mismatch stops the run, except one the field's
    check_slack allows (counted in the report as within_slack). Keys and fields are printed, amounts
    are not."""
    entries = [e for e in contract.sensitive if e.get("rule") == "line_total"]
    if not entries:
        return {}
    hits: list[str] = []
    bad_keys: set[str] = set()
    other_names: set[str] = set()
    slack_used = 0
    for row in table.rows:
        key = row_key(row, contract) or "?"
        for entry in entries:
            opts = entry["with"]
            real_sums, other_name = real[(opts["lines"], opts["sum"])]
            def value_of(name: str) -> str:
                value = (row.get(name) or "").strip()
                if not value:
                    raise AnonymiserError(MSG_NO_OPTION.format(rule=entry["rule"], path=entry["field"],
                                                               name=name, key=key))
                return value
            expected = rounded_total(real_sums[(row.get(opts["via"]) or "").strip()], opts, value_of, entry["field"])
            actual = row.get(entry["field"])
            if actual is None or not actual.strip() or not within_slack(as_decimal(actual), expected,
                                                                        opts.get("check_slack", 0)):
                hits.append(f"  {key}, {entry['field']}")
                bad_keys.add(key)
                other_names.add(other_name)
            elif as_decimal(actual) != expected:
                slack_used += 1
    if hits:
        more = f"\n  … and {len(hits) - TOTALS_MAX_LINES} more" if len(hits) > TOTALS_MAX_LINES else ""
        raise AnonymiserError(MSG_TOTALS.format(count=len(bad_keys), name=input_path.name,
                                                other_name=", ".join(sorted(other_names)),
                                                hits="\n".join(hits[:TOTALS_MAX_LINES]), more=more))
    return {"passed": True, "records": len(table.rows), "fields": [e["field"] for e in entries],
            "within_slack": slack_used}


def sequence_check(contract: Contract, input_path: Path, table: Table) -> dict:
    """The real numbers of the contract's keys.sequence field, which run 1, 2, 3, … within each series
    (type and year: VSz-2026): a warning on stderr, with the real numbers, for every gap between two
    numbers of the file, and for a series that does not start at 1 in a file covering 1 January. The
    anonymised numbers are permuted, so only the real ones show this. Returns counts for the report."""
    field_name = contract.sequence_field
    info = contract.parse_file_name(input_path.name)
    starts_year = info.range_from if info is not None else None
    series: dict[tuple[str, int], set[int]] = {}
    width: dict[tuple[str, int], int] = {}
    unrecognised = 0
    for row in table.rows:
        m = DOCUMENT_NUMBER_RE.fullmatch((row.get(field_name) or "").strip())
        if not m:
            unrecognised += 1
            continue
        s = (m[1], int(m[2]))
        series.setdefault(s, set()).add(int(m[3]))
        width[s] = len(m[3])
    warnings: list[str] = []
    gaps = missing = 0
    for (prefix, year), numbers in sorted(series.items()):
        name = f"{prefix}-{year}"
        number = lambda n: f"{name}/{n:0{width[(prefix, year)]}d}"
        ordered = sorted(numbers)
        if starts_year is not None and starts_year <= date(year, 1, 1) and ordered[0] > 1:
            gaps, missing = gaps + 1, missing + ordered[0] - 1
            warnings.append(MSG_SEQUENCE_START.format(name=input_path.name, field=field_name, series=name,
                                                      first=number(ordered[0]), missing=ordered[0] - 1))
        for before, after in zip(ordered, ordered[1:]):
            if after - before > 1:
                gaps, missing = gaps + 1, missing + after - before - 1
                warnings.append(MSG_SEQUENCE_GAP.format(name=input_path.name, field=field_name, series=name,
                                                        missing=after - before - 1,
                                                        before=number(before), after=number(after)))
    for line in warnings[:SEQUENCE_MAX_LINES]:
        print(line, file=sys.stderr)
    if len(warnings) > SEQUENCE_MAX_LINES:
        print(MSG_SEQUENCE_MORE.format(name=input_path.name, more=len(warnings) - SEQUENCE_MAX_LINES), file=sys.stderr)
    if unrecognised:
        print(MSG_SEQUENCE_UNRECOGNISED.format(name=input_path.name, count=unrecognised, field=field_name),
              file=sys.stderr)
    return {"field": field_name, "series": len(series), "gaps": gaps, "missing_numbers": missing,
            "unrecognised": unrecognised}


def lookup_values(contract: Contract, input_path: Path, table: Table) -> dict[str, dict[str, str]]:
    """Record key → the fields the contract's lookups take from another source's file of the same
    period (real values: the lookup file is the real export lying next to this one)."""
    out: dict[str, dict[str, str]] = {}
    for lookup in contract.lookups:
        other = load_contract(lookup["from"])
        other_path = _same_period_file(contract, input_path, other, lookup["field"])
        other_name = other_path.name
        via = lookup["via"]
        index = {r[via].strip(): r[lookup["field"]] for r in read_table(other_path, other).rows if r.get(via)}
        for row in table.rows:
            value = (row.get(via) or "").strip()
            key = row_key(row, contract) or "?"
            if value not in index:
                raise AnonymiserError(MSG_LOOKUP_MISSING.format(other_name=other_name, via=via, value=value,
                                                                key=key, name=input_path.name))
            out.setdefault(key, {})[lookup["field"]] = index[value]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Anonymise one real export file.")
    ap.add_argument("source_id", help="contract name, e.g. partner_export")
    ap.add_argument("input", type=Path, help="the real export file (outside the repo)")
    ap.add_argument("--full", action="store_true", help="this is a full export of a delta source")
    ap.add_argument("--ts", help="export time YYYY_MM_DD_HH_MM_SS (default: the file's modification time)")
    args = ap.parse_args(argv)

    try:
        input_path = args.input.resolve()
        if input_path.is_relative_to(REPO_ROOT):
            raise AnonymiserError(MSG_INSIDE_REPO.format(path=input_path))
        ts = datetime.strptime(args.ts, "%Y_%m_%d_%H_%M_%S").replace(tzinfo=LOCAL_TZ) if args.ts else None
        paths = data_paths()
        lo, hi = anon_factor_range()
        pseudo = Pseudonymiser(anon_key(), lo, hi, list_range=anon_list_factor_range(),
                               cost_range=anon_cost_factor_range())
        out, rep, report = anonymise_file(args.source_id, input_path, paths.inbox, paths.reports,
                                          pseudo, full=args.full, ts=ts)
    except (AnonymiserError, ContractError, SettingsError, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(MSG_DONE.format(records=report["records"], output=out, report=rep,
                          fp=report["key_fingerprint"], checked=report["leak_check"]["real_values_checked"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
