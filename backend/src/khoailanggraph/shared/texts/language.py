"""The languages that the app supports: it is shown in them, writes its documents in them and
tells its search queries apart by them."""

from __future__ import annotations

from enum import StrEnum
from typing import Final


class Language(StrEnum):
    """A language that the app supports, by its ISO 639-1 code."""

    EN = "en"
    VI = "vi"

    @property
    def english_name(self) -> str:
        """The name of the language in English, as a prompt names it to a model."""
        return ENGLISH_NAMES[self]


ENGLISH_NAMES: Final[dict[Language, str]] = {
    Language.EN: "English",
    Language.VI: "Vietnamese",
}
