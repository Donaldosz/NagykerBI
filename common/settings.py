"""Settings shared by every component.

Values come from .env in the repo root (never committed) or from the
environment. They are read when needed, not at import time, so tests can
override them.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

# ── Config ──────────────────────────────────────────────────────────────
REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCES_DIR = REPO_ROOT / "sources"
SQL_DIR = REPO_ROOT / "sql"
DEFAULT_DATA_DIR = REPO_ROOT / "data"
LOCAL_TZ = ZoneInfo("Europe/Budapest")   # file timestamps are local time

MSG_NO_KEY = (
    "ANON_KEY is missing or not 64 hex characters. Generate one with\n"
    '  python -c "import secrets; print(secrets.token_hex(32))"\n'
    "and put it in .env."
)
MSG_BAD_FACTOR = "ANON_FACTOR_MIN and ANON_FACTOR_MAX must satisfy 0 < MIN < MAX <= 1."
MSG_BAD_LIST_FACTOR = ("ANON_LIST_FACTOR_MIN and ANON_LIST_FACTOR_MAX must satisfy 1 <= MIN < MAX: an "
                       "anonymised list price must stay above every anonymised price charged.")
MSG_BAD_COST_FACTOR = ("ANON_COST_FACTOR_MIN and ANON_COST_FACTOR_MAX must satisfy 0 < MIN < MAX < "
                       "ANON_FACTOR_MIN ({partner_min}): an anonymised cost must stay below every anonymised "
                       "price charged.")
MSG_NO_FACTOR = ("{var} is missing from .env or is not a number. The anonymiser has no default ranges: set "
                 "all six ANON_*FACTOR_MIN/MAX values, in the order .env.example gives.")
# ────────────────────────────────────────────────────────────────────────

load_dotenv(REPO_ROOT / ".env")


class SettingsError(RuntimeError):
    """A setting is missing or invalid."""


@dataclass(frozen=True)
class DataPaths:
    root: Path

    @property
    def inbox(self) -> Path:
        return self.root / "inbox"

    @property
    def archive(self) -> Path:
        return self.root / "archive"

    @property
    def rejected(self) -> Path:
        return self.root / "rejected"

    @property
    def reports(self) -> Path:
        return self.root / "reports"

    def ensure(self) -> "DataPaths":
        for p in (self.inbox, self.archive, self.rejected, self.reports):
            p.mkdir(parents=True, exist_ok=True)
        return self


def data_paths() -> DataPaths:
    root = os.environ.get("DATA_DIR") or DEFAULT_DATA_DIR
    return DataPaths(Path(root)).ensure()


def anon_key() -> bytes:
    raw = os.environ.get("ANON_KEY", "").strip()
    try:
        key = bytes.fromhex(raw)
    except ValueError:
        raise SettingsError(MSG_NO_KEY) from None
    if len(key) != 32:
        raise SettingsError(MSG_NO_KEY)
    return key


def _range(name: str) -> tuple[Decimal, Decimal]:
    """(MIN, MAX) of a factor range, from the environment (.env). There is no default: a value left
    out stops the anonymiser instead of being filled in silently."""
    values = []
    for end in ("MIN", "MAX"):
        var = f"{name}_{end}"
        try:
            value = Decimal(os.environ.get(var, "").strip())
        except InvalidOperation:
            raise SettingsError(MSG_NO_FACTOR.format(var=var)) from None
        if not value.is_finite():
            raise SettingsError(MSG_NO_FACTOR.format(var=var))
        values.append(value)
    return values[0], values[1]


def anon_factor_range() -> tuple[Decimal, Decimal]:
    """The partner factor: every amount of a partner's documents."""
    lo, hi = _range("ANON_FACTOR")
    if not (Decimal(0) < lo < hi <= Decimal(1)):
        raise SettingsError(MSG_BAD_FACTOR)
    return lo, hi


def anon_list_factor_range() -> tuple[Decimal, Decimal]:
    """An item's list-price factor: at least 1, so list prices stay above the prices charged."""
    lo, hi = _range("ANON_LIST_FACTOR")
    if not (Decimal(1) <= lo < hi):
        raise SettingsError(MSG_BAD_LIST_FACTOR)
    return lo, hi


def anon_cost_factor_range() -> tuple[Decimal, Decimal]:
    """An item's purchase-price factor: below every partner factor, so costs stay below the prices
    charged and an anonymised margin never turns negative where the real one is positive."""
    lo, hi = _range("ANON_COST_FACTOR")
    partner_min = anon_factor_range()[0]
    if not (Decimal(0) < lo < hi < partner_min):
        raise SettingsError(MSG_BAD_COST_FACTOR.format(partner_min=partner_min))
    return lo, hi
