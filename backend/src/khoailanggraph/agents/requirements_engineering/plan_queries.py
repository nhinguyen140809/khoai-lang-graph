"""The search queries that a plan suggests, for a run whose agent searched for nothing."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

_WORD = re.compile("[A-Za-z][A-Za-z'\\u2019-]{2,}")
_STOP_WORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "both",
        "by",
        "for",
        "from",
        "in",
        "into",
        "of",
        "on",
        "or",
        "that",
        "the",
        "their",
        "them",
        "these",
        "they",
        "this",
        "to",
        "under",
        "who",
        "would",
        "with",
        "such",
    ]
)
_WORDS_OF_A_TERM = 4
_WORDS_OF_THE_IDEA = 6


def research_queries(
    topics: Sequence[str], stakeholder_types: Sequence[str], idea: str = ""
) -> list[str]:
    """One query for each stakeholder type and each topic, or one for the idea when the plan names
    neither. A plan writes whole sentences and a search engine answers keywords, so each sentence
    is cut to its first content words."""
    needs = [f"{words} needs" for words in map(_keywords, stakeholder_types) if words]
    subjects = [words for words in map(_keywords, topics) if words]
    return needs + subjects or [f"{_keywords(idea, _WORDS_OF_THE_IDEA)} stakeholder needs".strip()]


def _keywords(sentence: str, limit: int = _WORDS_OF_A_TERM) -> str:
    words = _WORD.findall(sentence)
    return " ".join([word for word in words if word.casefold() not in _STOP_WORDS][:limit])
