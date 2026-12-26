"""The id of a user, which the requests of a signed-in user and every module that keeps what a user
owns carry."""

from __future__ import annotations

from typing import NewType
from uuid import UUID

UserId = NewType("UserId", UUID)


def parse_user_id(text: str) -> UserId:
    """The user id that the text writes; a text that is not a UUID raises `ValueError`."""
    return UserId(UUID(text))
