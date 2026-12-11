"""Reading XML exports record by record, with paths relative to the record."""
from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path

from common.contract import Contract, ContractError

# ── Config ──────────────────────────────────────────────────────────────
REPLACEMENT_CHAR = "\ufffd"         # what an editor writes for a byte it could not decode
MSG_REPLACED = ("{name} contains the replacement character \ufffd (U+FFFD): someone opened and saved it "
                "with the wrong encoding, and the accented letters are lost. Use the original file "
                "from the source, never a re-saved copy.")
UTF8_NAMES = {"utf-8", "utf8"}
MSG_MISLABELLED = ("{name} says it is {declared}, but its bytes are UTF-8: an editor re-saved it and kept "
                   "the old declaration, so every accented letter would be read wrong. Use the original "
                   "file from the source, never a re-saved copy.")
MSG_FOREIGN = ("{name}: unexpected element <{tag}> in <{parent}>; the contract expects only <{expected}> "
               "there (xml.record and xml.empty in sources/{source}.yml).")
MSG_NOT_EMPTY = ("{name}: <{tag}> under <{root}> holds data, but the contract expects it empty "
                 "(xml.empty in sources/{source}.yml). The export now fills it: tell the developer.")
# ────────────────────────────────────────────────────────────────────────

_DECLARED = re.compile(rb"""^\s*<\?xml[^>]*\bencoding\s*=\s*["']([A-Za-z0-9._-]+)["']""")


def read_tree(path: Path, contract: Contract) -> ET.ElementTree:
    data = path.read_bytes()
    if REPLACEMENT_CHAR.encode("utf-8") in data:          # in any encoding: these bytes never occur in real text
        raise ContractError(MSG_REPLACED.format(name=path.name))
    declared = _DECLARED.match(data)
    if declared and declared[1].decode().lower() not in UTF8_NAMES and not data.isascii():
        try:                                              # real ISO-8859-2 text is never valid UTF-8
            data.decode("utf-8")
        except UnicodeDecodeError:
            pass
        else:
            raise ContractError(MSG_MISLABELLED.format(name=path.name, declared=declared[1].decode()))
    root = ET.fromstring(data)
    if root.tag != contract.xml_root:
        raise ContractError(
            f"{path.name}: root element is <{root.tag}>, the contract expects <{contract.xml_root}>."
        )
    check_structure(root, contract, path.name)
    return ET.ElementTree(root)


def check_structure(root: ET.Element, contract: Contract, name: str = "the file") -> None:
    """Everything outside the records is what the contract expects: the containers on the record
    path (xml.record, e.g. products/product) and, under the root, the elements listed in xml.empty,
    which must hold nothing. Anything else would be data that no rule has seen."""
    level = [root]
    for depth, tag in enumerate(contract.xml_record_path):
        below = []
        for parent in level:
            for el in parent:
                if el.tag == tag:
                    below.append(el)
                elif depth == 0 and el.tag in contract.xml_empty:
                    if len(el) or (el.text or "").strip():
                        raise ContractError(MSG_NOT_EMPTY.format(name=name, tag=el.tag, root=root.tag,
                                                                 source=contract.source_id))
                else:
                    raise ContractError(MSG_FOREIGN.format(name=name, tag=el.tag, parent=parent.tag,
                                                           expected=tag, source=contract.source_id))
        level = below


def records(tree: ET.ElementTree, contract: Contract) -> list[ET.Element]:
    """The record elements, found along the record path below the root (xml.record)."""
    level = [tree.getroot()]
    for tag in contract.xml_record_path:
        level = [el for parent in level for el in parent if el.tag == tag]
    return level


def walk(element: ET.Element, prefix: str = "") -> Iterator[tuple[str, ET.Element, ET.Element]]:
    """Yield (path, element, parent) for every descendant, depth first, in document order."""
    for child in element:
        path = f"{prefix}/{child.tag}" if prefix else child.tag
        yield path, child, element
        yield from walk(child, path)


def leaf_text(element: ET.Element) -> str | None:
    """Text of a leaf element; empty or whitespace-only becomes None."""
    text = element.text
    if text is None or text.strip() == "":
        return None
    return text


def child(element: ET.Element, tag: str) -> ET.Element | None:
    """The first direct child with this tag. Not ElementPath: tags may be column headers with
    spaces or dots ("Nettó összeg", "S.sz."), which find() would misread."""
    return next((c for c in element if c.tag == tag), None)


def record_key(record: ET.Element, contract: Contract) -> str | None:
    values = [leaf_text(child(record, k)) if child(record, k) is not None else None
              for k in contract.primary_key]
    if any(v is None for v in values):
        return None
    return "|".join(v.strip() for v in values)


def record_to_dict(record: ET.Element, contract: Contract) -> tuple[dict, list[str]]:
    """Convert one record to a JSON-ready dict.

    Containers listed under xml.lists always become arrays (an empty one
    becomes []). Leaves become text or None. Values are never typed here.
    Fields listed under `dropped` are left out (data minimisation, in every
    environment). Returns the dict and the paths the contract does not know
    (schema drift).
    """
    lists = set(contract.xml_lists)
    unknown: list[str] = []

    def convert(el: ET.Element, path: str):
        if path and not contract.is_known(path):
            unknown.append(path)
        children = list(el)
        if path in lists:
            return [convert(child, f"{path}/{child.tag}") for child in children
                    if not contract.is_dropped(f"{path}/{child.tag}")]
        if not children:
            return leaf_text(el)
        out: dict = {}
        repeated: set[str] = set()
        for child in children:
            child_path = f"{path}/{child.tag}" if path else child.tag
            if contract.is_dropped(child_path):
                continue
            value = convert(child, child_path)
            if child.tag in out:                 # unexpected repetition: keep all
                if child.tag not in repeated:
                    out[child.tag] = [out[child.tag]]
                    repeated.add(child.tag)
                out[child.tag].append(value)
            else:
                out[child.tag] = value
        return out

    return convert(record, ""), sorted(set(unknown))


def payload_hash(payload: dict) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
