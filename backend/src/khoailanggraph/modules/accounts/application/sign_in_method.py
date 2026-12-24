"""One way for a user to prove who they are. A password is one such way; a passkey or an outside
identity provider would each be another, behind the same interface, and opening a session does
not depend on which one was used."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from khoailanggraph.modules.accounts.domain.user import User


class SignInMethod[Credentials](Protocol):
    """Finds the user that some credentials prove, or refuses them."""

    async def identify_user(self, credentials: Credentials) -> User:
        """The user whom the credentials prove; `unauthenticated` when they prove no one. It never
        tells which part of the credentials was wrong."""
        ...
