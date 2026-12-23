"""The languages that the app is shown in and that it writes documents in."""

from __future__ import annotations

from enum import StrEnum


class Language(StrEnum):
    """A language of the app and of the documents it writes."""

    EN = "en"
    VI = "vi"
