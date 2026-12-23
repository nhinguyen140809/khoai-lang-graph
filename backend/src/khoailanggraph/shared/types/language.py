"""The languages that the app supports: it is shown in them, writes its documents in them and
tells its search queries apart by them."""

from __future__ import annotations

from enum import StrEnum


class Language(StrEnum):
    """A language that the app supports, by its ISO 639-1 code."""

    EN = "en"
    VI = "vi"
