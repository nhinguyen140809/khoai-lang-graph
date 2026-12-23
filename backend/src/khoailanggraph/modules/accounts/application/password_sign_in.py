"""Signing in with an email address and a password."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.domain import messages
from khoailanggraph.modules.accounts.domain.user import normalized_email
from khoailanggraph.shared.types.errors import AppError, ErrorCode

if TYPE_CHECKING:
    from khoailanggraph.modules.accounts.application.ports import PasswordHasher
    from khoailanggraph.modules.accounts.domain.repositories import UserRepository
    from khoailanggraph.modules.accounts.domain.user import User


@dataclass(frozen=True, slots=True)
class PasswordCredentials:
    """An email address and the password typed for it."""

    email: str
    password: str


class PasswordSignInMethod:
    """The password as a sign-in method. A hash made in an older way is replaced by a new one
    when the password matches it."""

    def __init__(self, users: UserRepository, passwords: PasswordHasher) -> None:
        self._users = users
        self._passwords = passwords

    async def identify_user(self, credentials: PasswordCredentials) -> User:
        """The user of the email address when the password matches; `401` otherwise."""
        user = await self._users.by_email(normalized_email(credentials.email))
        stored = user.password_hash.strip() if user is not None and user.password_hash else ""
        if user is None or not stored:
            raise AppError(ErrorCode.UNAUTHENTICATED, messages.SIGN_IN_FAILED)
        check = self._passwords.verify_and_renew(credentials.password, stored)
        if not check.matches:
            raise AppError(ErrorCode.UNAUTHENTICATED, messages.SIGN_IN_FAILED)
        if check.renewed_hash is not None:
            user.password_hash = check.renewed_hash
            await self._users.save(user)
        return user
