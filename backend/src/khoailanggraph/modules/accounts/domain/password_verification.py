"""Checking a typed password against the hash that a user keeps, the same way for every
operation that asks for the password."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.accounts.domain.password_check import PasswordCheck

if TYPE_CHECKING:
    from khoailanggraph.modules.accounts.domain.user import User

# What a user without a password, or with an empty stored hash, gets for any password.
_NO_MATCH = PasswordCheck(matches=False, renewed_hash=None)


class PasswordHasher(Protocol):
    """Hashes a password for storage and checks one against a stored hash."""

    def hash_password(self, password: str) -> str:
        """The hash to store for a password."""
        ...

    def verify_and_renew(self, password: str, stored: str) -> PasswordCheck:
        """Whether the password matches the stored hash, and the hash to store in its place when
        the stored one was made in an older way."""
        ...


class PasswordVerifier:
    """Checks the password of a user: the stored hash is read without the whitespace around
    it, and a user without one matches no password."""

    def __init__(self, passwords: PasswordHasher) -> None:
        self._passwords = passwords

    def verify(self, user: User, password: str) -> PasswordCheck:
        """Whether the password is the user's, and the hash to store in place of an older one."""
        stored = (user.password_hash or "").strip()
        if not stored:
            return _NO_MATCH
        return self._passwords.verify_and_renew(password, stored)
