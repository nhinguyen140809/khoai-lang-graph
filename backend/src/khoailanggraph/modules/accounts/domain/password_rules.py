"""What a new password must be."""

from __future__ import annotations

from dataclasses import dataclass

from khoailanggraph.modules.accounts.domain import messages


@dataclass(frozen=True, slots=True)
class PasswordRules:
    """What a new password must be, set by the deployment."""

    min_length: int

    def too_short_message(self, password: str) -> str | None:
        """Why the password is too short; None when it is long enough."""
        if len(password) >= self.min_length:
            return None
        return messages.PASSWORD_TOO_SHORT.format(length=self.min_length)
