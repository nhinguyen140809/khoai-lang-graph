"""What checking a password against a stored hash tells."""

from __future__ import annotations

from typing import NamedTuple


class PasswordCheck(NamedTuple):
    """Whether the password matches, and the hash to store in place of the stored one when that
    was made in an older way; None when the stored hash stays."""

    matches: bool
    renewed_hash: str | None
