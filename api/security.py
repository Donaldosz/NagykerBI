"""Passwords and session tokens, shared by the API and tools.lookup_users (no web code here).

Passwords are hashed with Argon2id at argon2-cffi's defaults (RFC 9106's low-memory set: 64 MiB,
3 passes, 4 lanes), above the OWASP minimum. The hash string carries its own settings, so when the
settings change (a library upgrade, a value tuned on the server), needs_rehash() tells the login to
store a new hash: the only moment the plain password is at hand.
"""
from __future__ import annotations

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from api.config import PASSWORD_MAX, PASSWORD_MIN, PASSWORD_MIN_DISTINCT, PASSWORD_BLOCKED_WORDS

# ── Config ──────────────────────────────────────────────────────────────
TEMP_ALPHABET = "abcdefghijkmnpqrstuvwxyzACDEFGHJKLMNPQRTUVWXY34679"   # no 0/O, 1/l/I, 2/Z, 5/S, 8/B
TEMP_GROUPS, TEMP_GROUP_LEN = 4, 5                                     # e.g. k7Qmx-T9pae-…: 23 characters
TOKEN_BYTES = 32                                                        # 256 random bits per session
# ────────────────────────────────────────────────────────────────────────

_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))   # checked for an unknown username: same time


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str | None, password: str) -> bool:
    """True when `password` matches. Without a stored hash (an unknown username) a dummy hash is
    checked anyway, so the answer takes as long and does not tell which usernames exist."""
    try:
        return _hasher.verify(stored_hash or _DUMMY_HASH, password) and stored_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    return _hasher.check_needs_rehash(stored_hash)


def password_problem(password: str, username: str, display_name: str,
                     blocked_words: tuple[str, ...] = PASSWORD_BLOCKED_WORDS) -> str | None:
    """Why a new password is refused (an error code), or None. NIST SP 800-63B-4: a minimum length
    and a check against predictable values, no rules on character classes, no expiry."""
    if len(password) < PASSWORD_MIN:
        return "password_too_short"
    if len(password) > PASSWORD_MAX:
        return "password_too_long"
    folded = password.casefold()
    words = {username.casefold(), *blocked_words,
             *(part.casefold() for part in display_name.replace("-", " ").split() if len(part) >= 4)}
    if len(set(folded)) < PASSWORD_MIN_DISTINCT or any(w and w in folded for w in words):
        return "password_too_predictable"
    return None


def temporary_password() -> str:
    """A random password for a new or reset account, easy to read out: 4 groups of 5."""
    return "-".join("".join(secrets.choice(TEMP_ALPHABET) for _ in range(TEMP_GROUP_LEN))
                    for _ in range(TEMP_GROUPS))


def new_token() -> tuple[str, bytes]:
    """A session token for the cookie and its SHA-256, the only form the database keeps: a copy of
    the session table gives no session."""
    token = secrets.token_urlsafe(TOKEN_BYTES)
    return token, token_hash(token)


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()
