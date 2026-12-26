"""Signing in with an email address and a password."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.application.auth.sign_in_method import SignInMethod
from khoailanggraph.modules.accounts.domain import messages
from khoailanggraph.modules.accounts.domain.user import normalized_email
from khoailanggraph.shared.types.errors import AppError, ErrorCode

if TYPE_CHECKING:
    from khoailanggraph.modules.accounts.domain.password_verification import PasswordVerifier
    from khoailanggraph.modules.accounts.domain.repositories import UserRepository
    from khoailanggraph.modules.accounts.domain.user import User


@dataclass(frozen=True, slots=True)
class PasswordCredentials:
    """An email address and the password typed for it."""

    email: str
    password: str


class PasswordSignInMethod(SignInMethod[PasswordCredentials]):
    """The password as a sign-in method. A hash made in an older way is replaced by a new one
    when the password matches it."""

    def __init__(self, users: UserRepository, verifier: PasswordVerifier) -> None:
        self._users = users
        self._verifier = verifier

    async def identify_user(self, credentials: PasswordCredentials) -> User:
        """The user of the email address when the password matches; `unauthenticated` otherwise."""
        user = await self._users.by_email(normalized_email(credentials.email))
        if user is None:
            raise AppError(ErrorCode.UNAUTHENTICATED, messages.SIGN_IN_FAILED)
        check = self._verifier.verify(user, credentials.password)
        if not check.matches:
            raise AppError(ErrorCode.UNAUTHENTICATED, messages.SIGN_IN_FAILED)
        if check.renewed_hash is not None:
            user.renew_password_hash(check.renewed_hash)
            await self._users.save(user)
        return user
