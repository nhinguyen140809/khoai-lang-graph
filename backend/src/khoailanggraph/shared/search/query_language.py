"""The language that a search query is written in, so that a search can add the words of that
language."""

from __future__ import annotations

import re

from khoailanggraph.shared.types.language import Language

# Letters of Vietnamese that no other common language in Latin letters has.
_VIETNAMESE_LETTER = re.compile("[ăđơưạ-ỹ]", re.IGNORECASE)


def language_of(query: str) -> Language:
    """The language of a query; Vietnamese without its marks counts as English."""
    return Language.VI if _VIETNAMESE_LETTER.search(query) else Language.EN
