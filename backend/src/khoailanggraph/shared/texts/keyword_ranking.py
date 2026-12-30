"""A keyword search over short texts: the words of a query as a search box reads them, and the
texts that hold them, the best first.

A text has named fields, each with a weight. A word matches a word of a field when both are the
same after case folding; it also matches, for half as much, when they are the same only once the
accents are left out, so that "tai khoan" finds "tài khoản" and the text with the accents ranks
first. As in a search box that searches while one types, the last word of the query also matches
the start of a word, for half as much, so that "REQ-00" finds REQ-001 and "room" finds "rooms".
The score is BM25F: BM25 over the fields, each field counted by its weight.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.shared.texts.plain_text import ELLIPSIS, collapse_whitespace, page_of

if TYPE_CHECKING:
    from collections.abc import Sequence

# The usual values of the two parameters of BM25 (Robertson and Zaragoza, "The Probabilistic
# Relevance Framework: BM25 and Beyond", 2009): how fast the score of a word stops growing with
# its count, and how much the length of a field lowers it.
BM25_K1 = 1.2
BM25_B = 0.75
# How much a word counts when it matches only once the accents are left out.
UNACCENTED_MATCH_WEIGHT = 0.5
# How much the last word of a query counts when it matches only the start of a word.
PREFIX_MATCH_WEIGHT = 0.5

# A word is a run of letters and digits; an underscore or a dash ends it, so that a key such as
# REQ-003 is the two words "req" and "003".
_WORD = re.compile(r"[^\W_]+")
# A part of a query: a phrase in double quotes, or a run of characters without a space.
_QUERY_PART = re.compile(r'(-?)"([^"]*)"|(\S+)')
_EXCLUDED_MARK = "-"
_QUOTE = '"'
# The accents that a decomposed letter carries.
_COMBINING_MARK = re.compile(r"[\u0300-\u036f]")
# A word of a term starts and ends where no letter or digit is next to it, and the words of a
# phrase have only spaces and signs between them, as the split of a text into words reads them.
_WORD_CHAR = r"[^\W_]"
_WORD_CHAR_PATTERN = re.compile(_WORD_CHAR)
_BETWEEN_WORDS = r"[\W_]+"


class RankedField(Protocol):
    """One field of a text to rank."""

    @property
    def name(self) -> str:
        """What the caller calls the field, given back as the field that matched best."""
        ...

    @property
    def text(self) -> str:
        """The words of the field."""
        ...

    @property
    def weight(self) -> float:
        """How much a match in this field counts against a match in a field of weight 1."""
        ...


class TextToRank(Protocol):
    """One text to rank: an id that the caller chose, and its fields."""

    @property
    def text_id(self) -> str:
        """The id of the text, given back with its rank."""
        ...

    @property
    def fields(self) -> Sequence[RankedField]:
        """The fields of the text that the search reads."""
        ...


@dataclass(frozen=True, slots=True)
class KeywordTerm:
    """A word or a phrase of a query, as its words in order, case folded. The last word of a term
    with `matches_prefix` also matches the start of a longer word."""

    words: tuple[str, ...]
    matches_prefix: bool = False


@dataclass(frozen=True, slots=True)
class KeywordQuery:
    """The terms of a query: a text holds every required term and none of the excluded ones."""

    required_terms: tuple[KeywordTerm, ...]
    excluded_terms: tuple[KeywordTerm, ...] = ()

    @property
    def is_empty(self) -> bool:
        """Whether the query has no word that a text must hold."""
        return not self.required_terms


@dataclass(frozen=True, slots=True)
class RankedText:
    """A text that holds the query: its score, its best field, and the words around the match."""

    text_id: str
    score: float
    matched_field: str
    match_excerpt: str


def parse_keyword_query(query: str) -> KeywordQuery:
    """The terms of a query written as in a web search box: words, phrases in double quotes, and a
    `-` before a word or a phrase that a text must not hold. A quote without its pair counts as a
    space, so no query is an error. A word that the folding splits, such as REQ-003, is a phrase.
    The last part of the query matches as a prefix when it is a word that a text must hold."""
    balanced = query if query.count(_QUOTE) % 2 == 0 else query.replace(_QUOTE, " ")
    parts = list(_QUERY_PART.finditer(balanced))
    required: list[KeywordTerm] = []
    excluded: list[KeywordTerm] = []
    for index, part in enumerate(parts):
        quoted_mark, quoted, bare = part.groups()
        is_excluded = bool(quoted_mark) or (
            bare is not None and bare.startswith(_EXCLUDED_MARK) and len(bare) > 1
        )
        text = quoted if quoted is not None else bare.removeprefix(_EXCLUDED_MARK)
        words = _folded_words(text)
        if not words:
            continue
        is_last_word = index == len(parts) - 1 and quoted is None and not is_excluded
        term = KeywordTerm(words, matches_prefix=is_last_word)
        (excluded if is_excluded else required).append(term)
    return KeywordQuery(tuple(dict.fromkeys(required)), tuple(dict.fromkeys(excluded)))


def phrase_query(text: str) -> KeywordQuery:
    """A query that the words of the text match one after another, the last one also as the start
    of a word, as a search for a phrase reads it."""
    words = _folded_words(text)
    return KeywordQuery((KeywordTerm(words, matches_prefix=True),) if words else ())


def holds_keywords(text: str, query: KeywordQuery) -> bool:
    """Whether the text holds every required term of a query and no excluded one."""
    forms = _FieldForms.of_text(text)
    return (
        not query.is_empty
        and all(forms.holds(term) for term in query.required_terms)
        and not any(forms.holds(term) for term in query.excluded_terms)
    )


def rank_by_keywords(
    texts: Sequence[TextToRank], query: KeywordQuery, *, max_excerpt_chars: int | None
) -> list[RankedText]:
    """The texts that hold every required term of the query and no excluded one, the best first;
    texts with the same score keep their order in `texts`. With no `max_excerpt_chars`, the
    excerpts are left empty."""
    if query.is_empty:
        return []
    matched = [_MatchedText.of(text) for text in texts]
    text_counts = {
        term: sum(1 for text in matched if text.holds(term)) for term in query.required_terms
    }
    idf = {term: _idf(len(texts), count) for term, count in text_counts.items()}
    mean_lengths = _mean_field_lengths(texts)
    ranked = [
        text.ranked(idf, mean_lengths, max_excerpt_chars)
        for text in matched
        if all(text.holds(term) for term in query.required_terms)
        and not any(text.holds(term) for term in query.excluded_terms)
    ]
    return sorted(ranked, key=lambda text: -text.score)


def unaccented(text: str) -> str:
    """The text without its accents: each letter decomposed and its marks left out. A letter that
    has a precomposed form stays one letter, so the text keeps its length."""
    decomposed = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return _COMBINING_MARK.sub("", decomposed)


def _folded_words(text: str) -> tuple[str, ...]:
    """The words of the text, case folded."""
    return tuple(_WORD.findall(unicodedata.normalize("NFC", text).casefold()))


@cache
def _term_pattern(term: KeywordTerm) -> re.Pattern[str]:
    """Where an unaccented text holds the words of the term one after another, as whole words,
    the last one also as the start of a word when the term matches a prefix."""
    first, *rest = (re.escape(unaccented(word)) for word in term.words)
    # The pattern opens with the first word, so the search can jump to where that word is; the
    # check that no letter comes before it follows, as a look back over the word.
    no_letter_before = f"(?<!{_WORD_CHAR}{first})"
    words = _BETWEEN_WORDS.join(rest)
    between = _BETWEEN_WORDS if rest else ""
    word_end = "" if term.matches_prefix else f"(?!{_WORD_CHAR})"
    return re.compile(f"{first}{no_letter_before}{between}{words}{word_end}")


@dataclass(frozen=True, slots=True)
class _TermMatch:
    """How much a term counts in one field, and where it first appears."""

    count: float
    first_start: int


@dataclass(frozen=True, slots=True)
class _FieldForms:
    """A field with its words case folded, and without their accents."""

    name: str
    text: str
    weight: float
    folded: str
    unaccented_text: str

    @classmethod
    def of(cls, part: RankedField) -> _FieldForms:
        folded = unicodedata.normalize("NFC", part.text).casefold()
        return cls(part.name, part.text, part.weight, folded, unaccented(folded))

    @classmethod
    def of_text(cls, text: str) -> _FieldForms:
        folded = unicodedata.normalize("NFC", text).casefold()
        return cls("", text, 1.0, folded, unaccented(folded))

    def holds(self, term: KeywordTerm) -> bool:
        return _term_pattern(term).search(self.unaccented_text) is not None

    def match(self, term: KeywordTerm) -> _TermMatch | None:
        """How much the term counts in the field: 1 for each place that writes it as the query
        does, and less for a place that matches only without the accents or only the start of a
        word."""
        # Case folding can lengthen a letter, such as ß to ss; then the places in the two forms
        # differ, and a match counts in full, since its accents cannot be read.
        aligned = len(self.unaccented_text) == len(self.folded)
        count, first = 0.0, None
        for found in _term_pattern(term).finditer(self.unaccented_text):
            accented = not aligned or tuple(_WORD.findall(self.folded, *found.span())) == term.words
            whole = _WORD_CHAR_PATTERN.match(self.unaccented_text, found.end()) is None
            weight = 1.0 if accented else UNACCENTED_MATCH_WEIGHT
            count += weight if whole else weight * PREFIX_MATCH_WEIGHT
            first = found.start() if first is None else first
        return None if first is None else _TermMatch(count, first)


@dataclass(frozen=True, slots=True)
class _MatchedText:
    text_id: str
    fields: tuple[_FieldForms, ...]

    @classmethod
    def of(cls, text: TextToRank) -> _MatchedText:
        return cls(text.text_id, tuple(_FieldForms.of(part) for part in text.fields))

    def holds(self, term: KeywordTerm) -> bool:
        return any(part.holds(term) for part in self.fields)

    def ranked(
        self,
        idf: dict[KeywordTerm, float],
        mean_lengths: dict[str, float],
        max_excerpt_chars: int | None,
    ) -> RankedText:
        """The BM25F score: for each term, its counts in the fields, each scaled by the weight of
        the field and by the length of the field against the mean length of that field."""
        matches = [{term: part.match(term) for term in idf} for part in self.fields]
        field_scores = [0.0] * len(self.fields)
        score = 0.0
        for term, term_idf in idf.items():
            weighted = [
                0.0
                if (found := field_matches[term]) is None
                else part.weight * found.count / _length_norm(part, mean_lengths)
                for part, field_matches in zip(self.fields, matches, strict=True)
            ]
            total = sum(weighted)
            score += term_idf * total / (BM25_K1 + total)
            field_scores = [old + new for old, new in zip(field_scores, weighted, strict=True)]
        best = max(range(len(self.fields)), key=lambda index: field_scores[index])
        starts = [found.first_start for found in matches[best].values() if found is not None]
        excerpt = (
            ""
            if max_excerpt_chars is None
            else _excerpt(self.fields[best].text, min(starts, default=0), max_excerpt_chars)
        )
        return RankedText(self.text_id, score, self.fields[best].name, excerpt)


def _length_norm(part: _FieldForms, mean_lengths: dict[str, float]) -> float:
    # The length of a field is counted in characters, which grow with its words.
    mean = mean_lengths.get(part.name) or 1.0
    return 1 - BM25_B + BM25_B * len(part.text) / mean


def _mean_field_lengths(texts: Sequence[TextToRank]) -> dict[str, float]:
    totals: dict[str, list[int]] = {}
    for text in texts:
        for part in text.fields:
            totals.setdefault(part.name, []).append(len(part.text))
    return {name: sum(lengths) / len(lengths) for name, lengths in totals.items()}


def _idf(text_count: int, holding_count: int) -> float:
    """How rare a term is among the texts; the +1 keeps it above zero for a common term."""
    return math.log(1 + (text_count - holding_count + 0.5) / (holding_count + 0.5))


def _excerpt(field_text: str, match_start: int, max_chars: int) -> str:
    """The words of the field around the place of a match, on one line, with `...` where the
    field goes on."""
    text = unicodedata.normalize("NFC", field_text)
    # The match sits after a third of the excerpt, so that the words before it show too.
    start = max(0, match_start - max_chars // 3)
    if start > 0:
        space = text.rfind(" ", 0, start + 1)
        start = space + 1 if space >= 0 and space < match_start else start
    room = max_chars - (len(ELLIPSIS) if start > 0 else 0)
    page = page_of(text, start, room)
    cut_end = start + len(page) < len(text)
    if cut_end:
        page = page_of(text, start, room - len(ELLIPSIS))
    head = ELLIPSIS if start > 0 else ""
    tail = ELLIPSIS if cut_end else ""
    return f"{head}{collapse_whitespace(page)}{tail}"
