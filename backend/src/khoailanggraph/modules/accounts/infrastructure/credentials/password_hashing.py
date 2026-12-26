"""Password hashing: Argon2id for every new hash.

A hash made earlier with PBKDF2 is still checked, and the caller is told to replace it, since the
password is known only when it is checked.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import override

from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError
from pwdlib.hashers import HasherProtocol
from pwdlib.hashers.argon2 import Argon2Hasher

from khoailanggraph.modules.accounts.domain.password_check import PasswordCheck


class _Pbkdf2Reader(HasherProtocol):
    """Reads the hashes made before Argon2id: `pbkdf2_sha256$iterations$salt$hash`."""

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


class Argon2PasswordHasher:
    """Argon2id for new hashes, and the older PBKDF2 hashes read until they are renewed."""

    def hash_password(self, password: str) -> str:  # noqa: PLR6301 - the methods of a password hasher
        """The hash to store for a password."""
        return _HASHES.hash(password)

    def verify_and_renew(self, password: str, stored: str) -> PasswordCheck:  # noqa: PLR6301 - the methods of a password hasher
        """Whether the password matches the stored hash, and the hash to store in its place when
        the stored one was made in an older way."""
        try:
            return PasswordCheck(*_HASHES.verify_and_update(password, stored))
        except UnknownHashError:
            return PasswordCheck(matches=False, renewed_hash=None)
