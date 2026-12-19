"""Where each kind of document is searched. A new kind is an entry of `KINDS`, a new language is a
member of `Language` with its hints, and a new place to search is a member of `SourceGroup` and its
builder in `document_search`."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping


class SourceGroup(StrEnum):
    """Sources that hold the same sort of text and are searched together."""

    WEB = "web"
    # The web again, but only the sites that the agent prefers or that the hints suggest.
    SITES = "sites"
    PAPERS = "papers"
    COMMUNITIES = "communities"


class Language(StrEnum):
    """The languages that a query is told apart in."""

    ENGLISH = "en"
    VIETNAMESE = "vi"


# Letters of Vietnamese that no other common language in Latin letters has.
_VIETNAMESE_LETTER = re.compile("[ăđơưạ-ỹ]", re.IGNORECASE)


def language_of(query: str) -> Language:
    """The language of a query; Vietnamese without its marks counts as English."""
    return Language.VIETNAMESE if _VIETNAMESE_LETTER.search(query) else Language.ENGLISH


@dataclass(frozen=True)
class WebHints:
    """What helps to find a kind of document on the web, in one language."""

    # What such documents usually say, added to a query that says none of it.
    words: str = ""
    # Where people write them. They are searched next to the whole web, never instead of it. A long
    # list makes a search worse.
    sites: tuple[str, ...] = ()


@dataclass(frozen=True)
class DocumentKind:
    """How one kind of document is searched."""

    # The first group leads the results.
    groups: tuple[SourceGroup, ...]
    hints: Mapping[Language, WebHints] = field(default_factory=dict)
    # Whether the web is searched for news only.
    news: bool = False


_EN, _VI = Language.ENGLISH, Language.VIETNAMESE
_PAPERS_LEAD = (SourceGroup.PAPERS, SourceGroup.SITES, SourceGroup.WEB)
_WEB_LEADS = (SourceGroup.SITES, SourceGroup.WEB, SourceGroup.PAPERS)
_WEB_ONLY = (SourceGroup.SITES, SourceGroup.WEB)
_VIETNAMESE_FORUMS = ("voz.vn", "webtretho.com", "otofun.net")

# By the keys of the value list `source_type`.
KINDS: Mapping[str, DocumentKind] = {
    "study": DocumentKind(
        _PAPERS_LEAD, {_EN: WebHints("study findings"), _VI: WebHints("nghiên cứu")}
    ),
    "survey": DocumentKind(
        _WEB_LEADS, {_EN: WebHints("survey results"), _VI: WebHints("khảo sát")}
    ),
    "interview": DocumentKind(
        _WEB_LEADS, {_EN: WebHints("in-depth interviews"), _VI: WebHints("phỏng vấn")}
    ),
    "forum_thread": DocumentKind(
        (SourceGroup.SITES, SourceGroup.COMMUNITIES, SourceGroup.WEB),
        {
            _EN: WebHints(
                "forum discussion", ("quora.com", "stackexchange.com", "news.ycombinator.com")
            ),
            _VI: WebHints("diễn đàn", _VIETNAMESE_FORUMS),
        },
    ),
    "complaint_log": DocumentKind(
        _WEB_ONLY,
        {
            _EN: WebHints(
                "complaints reviews",
                ("trustpilot.com", "complaintsboard.com", "sitejabber.com", "justuseapp.com"),
            ),
            _VI: WebHints("phàn nàn", _VIETNAMESE_FORUMS),
        },
    ),
    "news": DocumentKind(_WEB_ONLY, {_EN: WebHints("news")}, news=True),
    "vendor": DocumentKind(
        _WEB_ONLY, {_EN: WebHints("product comparison"), _VI: WebHints("so sánh")}
    ),
}
# For a search that names no kind: everywhere.
ANY_KIND = DocumentKind(
    (SourceGroup.SITES, SourceGroup.WEB, SourceGroup.PAPERS, SourceGroup.COMMUNITIES)
)
