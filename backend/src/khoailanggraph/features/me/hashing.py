"""Password hashing and session token generation (server-side only).

A password is hashed with Argon2id. The hash of an older account, made with PBKDF2, still opens it
and is replaced at its next sign-in, when the password is known. Session tokens are raw secrets in
the cookie; only their SHA-256 hash is stored.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import override

from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError
from pwdlib.hashers import HasherProtocol
from pwdlib.hashers.argon2 import Argon2Hasher


class _Pbkdf2Reader(HasherProtocol):
    """Reads the hashes of accounts made before Argon2id: `pbkdf2_sha256$iterations$salt$hash`."""

    NAME = "pbkdf2_sha256"

    @classmethod
    @override
    def identify(cls, hash: str | bytes) -> bool:
        return _text(hash).startswith(f"{cls.NAME}$")

    @override
    def hash(self, password: str | bytes, *, salt: bytes | None = None) -> str:
        msg = "a new password is hashed with Argon2id"
        raise NotImplementedError(msg)

    @override
    def verify(self, password: str | bytes, hash: str | bytes) -> bool:
        try:
            _name, iterations, salt, digest = _text(hash).split("$")
            made = hashlib.pbkdf2_hmac(
                "sha256", _text(password).encode(), bytes.fromhex(salt), int(iterations)
            )
        except ValueError:
            return False
        return hmac.compare_digest(made.hex(), digest)

    @override
    def check_needs_rehash(self, hash: str | bytes) -> bool:
        return True


def _text(value: str | bytes) -> str:
    return value.decode() if isinstance(value, bytes) else value


# The first hasher makes the new hashes.
_HASHES = PasswordHash((Argon2Hasher(), _Pbkdf2Reader()))


def hash_password(password: str) -> str:
    """Hash a password for storage."""
    return _HASHES.hash(password)


def verify_password(password: str, stored: str) -> bool:
    """Constant-time check of a password against a stored hash."""
    return verify_and_renew(password, stored)[0]


def verify_and_renew(password: str, stored: str) -> tuple[bool, str | None]:
    """Whether the password matches the stored hash, and the hash to store in its place when the
    stored one was made in an older way."""
    try:
        return _HASHES.verify_and_update(password, stored)
    except UnknownHashError:
        return False, None


def new_session_token() -> str:
    """A fresh session token — the cookie value, never stored raw."""
    return secrets.token_urlsafe(32)


def session_token_hash(token: str) -> str:
    """The SHA-256 hash of a session token, what the sessions table keeps."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
