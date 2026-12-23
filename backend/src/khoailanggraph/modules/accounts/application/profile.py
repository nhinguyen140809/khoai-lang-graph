"""The profile of a user: what they show of themselves."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from khoailanggraph.modules.accounts.domain import messages
from khoailanggraph.shared.types.errors import FieldProblem, fields_invalid, unauthenticated
from khoailanggraph.shared.types.field_changes import FieldChanges

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.accounts.domain.repositories import UserRepository
    from khoailanggraph.modules.accounts.domain.user import User
    from khoailanggraph.shared.types.clock import Clock

# The most characters of a display name, once trimmed.
DISPLAY_NAME_MAX_LENGTH = 100
# The schemes that an avatar address may use: an address the browser loads as a picture.
AVATAR_URL_SCHEMES = frozenset({"http", "https"})


class ProfileField(StrEnum):
    """A field of the profile that a change may name, by its name in `User`."""

    DISPLAY_NAME = "display_name"
    AVATAR_URL = "avatar_url"


@dataclass(frozen=True, slots=True, kw_only=True)
class ProfileChanges(FieldChanges[ProfileField]):
    """The fields of the profile to change; a display name given as None is a problem, an avatar
    given as None removes the avatar."""

    display_name: str | None = None
    avatar_url: str | None = None


def profile_problems(changes: ProfileChanges) -> list[FieldProblem]:
    """The problems of the changes: the display name is a text with more than whitespace and at
    most `DISPLAY_NAME_MAX_LENGTH` characters once trimmed, the avatar is an `http` or `https`
    address."""
    problems: list[FieldProblem] = []
    if ProfileField.DISPLAY_NAME in changes.given:
        display_name = (changes.display_name or "").strip()
        if not display_name:
            problems.append(
                {"field": ProfileField.DISPLAY_NAME, "message": messages.DISPLAY_NAME_EMPTY}
            )
        elif len(display_name) > DISPLAY_NAME_MAX_LENGTH:
            problems.append(
                {
                    "field": ProfileField.DISPLAY_NAME,
                    "message": messages.TEXT_TOO_LONG.format(length=DISPLAY_NAME_MAX_LENGTH),
                }
            )
    avatar_url = changes.avatar_url
    if ProfileField.AVATAR_URL in changes.given and avatar_url is not None:
        address = urlsplit(avatar_url)
        if address.scheme not in AVATAR_URL_SCHEMES or not address.netloc:
            problems.append(
                {"field": ProfileField.AVATAR_URL, "message": messages.AVATAR_URL_NOT_WEB}
            )
    return problems


class Profiles:
    """What a user shows of themselves."""

    def __init__(self, users: UserRepository, *, clock: Clock) -> None:
        self._users = users
        self._clock = clock

    async def profile(self, user_id: UUID) -> User:
        """The account of a signed-in user; 401 when it no longer may sign in."""
        user = await self._users.by_id(user_id)
        if user is None or not user.may_sign_in():
            raise unauthenticated()
        return user

    async def update_profile(self, user_id: UUID, changes: ProfileChanges) -> User:
        """Change the fields that the changes name, after checking all of them; a change that
        leaves every field as it was saves nothing."""
        problems = profile_problems(changes)
        if problems:
            raise fields_invalid(problems)
        user = await self.profile(user_id)
        changed = False
        if ProfileField.DISPLAY_NAME in changes.given and changes.display_name is not None:
            display_name = changes.display_name.strip()
            changed |= display_name != user.display_name
            user.display_name = display_name
        if ProfileField.AVATAR_URL in changes.given:
            changed |= changes.avatar_url != user.avatar_url
            user.avatar_url = changes.avatar_url
        if changed:
            user.updated_at = self._clock()
            await self._users.save(user)
        return user
