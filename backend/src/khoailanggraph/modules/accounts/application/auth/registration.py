"""Creating an account with an email address and a password."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.domain import messages
from khoailanggraph.modules.accounts.domain.user import normalized_email
from khoailanggraph.shared.types.errors import field_invalid

if TYPE_CHECKING:
    from khoailanggraph.modules.accounts.application.auth.account_creation import AccountCreation
    from khoailanggraph.modules.accounts.domain.password_rules import PasswordRules
    from khoailanggraph.modules.accounts.domain.password_verification import PasswordHasher
    from khoailanggraph.modules.accounts.domain.repositories import UserReadRepository
    from khoailanggraph.modules.accounts.domain.user import User


class PasswordRegistration:
    """Creates an account that signs in with a password, without a session. An email address
    that has an account answers so, and nothing else."""

    def __init__(
        self,
        users: UserReadRepository,
        accounts: AccountCreation,
        *,
        passwords: PasswordHasher,
        rules: PasswordRules,
    ) -> None:
        self._users = users
        self._accounts = accounts
        self._passwords = passwords
        self._rules = rules

    async def register(self, email: str, password: str, display_name: str) -> User:
        """Create the account; the email address must be new and the password long enough."""
        email = normalized_email(email)
        if await self._users.by_email(email) is not None:
            raise field_invalid(field="email", message=messages.EMAIL_TAKEN)
        too_short = self._rules.too_short_message(password)
        if too_short is not None:
            raise field_invalid(field="password", message=too_short)
        return await self._accounts.create_account(
            email, display_name, password_hash=self._passwords.hash_password(password)
        )
