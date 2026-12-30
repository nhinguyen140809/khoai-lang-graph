"""How a keyword query is read and how the texts that hold it are ranked."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

import pytest

from khoailanggraph.shared.texts.keyword_ranking import (
    KeywordQuery,
    KeywordTerm,
    holds_keywords,
    parse_keyword_query,
    phrase_query,
    rank_by_keywords,
    unaccented,
)

_EXCERPT_CHARS = 60


@dataclass(frozen=True)
class _Field:
    name: str
    text: str
    weight: float = 1.0


@dataclass(frozen=True)
class _Text:
    text_id: str
    fields: tuple[_Field, ...]


def _text(text_id: str, body: str, title: str = "") -> _Text:
    return _Text(text_id, (_Field("title", title, 2.0), _Field("body", body)))


def _ranked_ids(texts: list[_Text], query: str) -> list[str]:
    ranked = rank_by_keywords(texts, parse_keyword_query(query), max_excerpt_chars=_EXCERPT_CHARS)
    return [text.text_id for text in ranked]


def test_the_accents_and_the_crossed_d_are_left_out() -> None:
    assert unaccented("Đăng nhập tài khoản") == "Dang nhap tai khoan"


def test_a_query_reads_words_phrases_and_excluded_terms() -> None:
    query = parse_keyword_query('book  "study room" -cancel -"late fee"')

    assert query == KeywordQuery(
        required_terms=(KeywordTerm(("book",)), KeywordTerm(("study", "room"))),
        excluded_terms=(KeywordTerm(("cancel",)), KeywordTerm(("late", "fee"))),
    )


def test_the_last_word_of_a_query_matches_as_a_prefix() -> None:
    query = parse_keyword_query("study room")

    assert query.required_terms == (
        KeywordTerm(("study",)),
        KeywordTerm(("room",), matches_prefix=True),
    )


def test_a_word_that_holds_a_dash_is_a_phrase() -> None:
    assert parse_keyword_query("-x REQ-003").required_terms == (
        KeywordTerm(("req", "003"), matches_prefix=True),
    )


def test_a_quote_without_its_pair_counts_as_a_space() -> None:
    query = parse_keyword_query('"study room')

    assert [term.words for term in query.required_terms] == [("study",), ("room",)]


def test_a_query_of_signs_only_has_no_term() -> None:
    assert parse_keyword_query(' - "" ').is_empty


def test_every_word_of_the_query_must_be_in_the_text() -> None:
    texts = [_text("a", "Students book a room"), _text("b", "Students wait")]

    assert _ranked_ids(texts, "students room") == ["a"]


def test_a_phrase_must_be_found_word_after_word() -> None:
    texts = [_text("a", "a study room is free"), _text("b", "a room to study")]

    assert _ranked_ids(texts, '"study room"') == ["a"]


def test_a_text_with_an_excluded_word_is_left_out() -> None:
    texts = [_text("a", "book a room"), _text("b", "book a room, then cancel it")]

    assert _ranked_ids(texts, "room -cancel") == ["a"]


def test_a_word_without_accents_finds_the_word_with_them() -> None:
    texts = [_text("a", "Sinh viên đăng nhập bằng tài khoản của trường")]

    assert _ranked_ids(texts, "tai khoan dang nhap") == ["a"]


def test_the_text_that_writes_the_accents_of_the_query_ranks_first() -> None:
    texts = [_text("a", "Mở tai khoan cho sinh viên"), _text("b", "Mở tài khoản cho sinh viên")]

    assert _ranked_ids(texts, "tài khoản") == ["b", "a"]


def test_a_decomposed_text_matches_a_composed_query() -> None:
    texts = [_text("a", unicodedata.normalize("NFD", "tài khoản"))]

    assert _ranked_ids(texts, "tài khoản") == ["a"]


def test_a_match_in_a_heavier_field_ranks_first() -> None:
    texts = [_text("a", "the room list", title="Opening hours"), _text("b", "", title="Room list")]

    assert _ranked_ids(texts, "room") == ["b", "a"]


def test_a_rarer_word_counts_for_more() -> None:
    texts = [
        _text("a", "room booking"),
        _text("b", "room projector"),
        _text("c", "room booking"),
        _text("d", "room booking projector"),
    ]

    ranked = rank_by_keywords(
        texts, parse_keyword_query("room projector"), max_excerpt_chars=_EXCERPT_CHARS
    )

    assert [text.text_id for text in ranked] == ["b", "d"]


def test_texts_with_the_same_score_keep_their_order() -> None:
    texts = [_text(text_id, "a free room") for text_id in ("c", "a", "b")]

    assert _ranked_ids(texts, "room") == ["c", "a", "b"]


def test_the_result_names_the_field_with_the_best_match() -> None:
    texts = [_text("a", "a room", title="Room bookings")]

    ranked = rank_by_keywords(texts, parse_keyword_query("room"), max_excerpt_chars=_EXCERPT_CHARS)

    assert ranked[0].matched_field == "title"


def test_the_excerpt_shows_the_words_around_the_match() -> None:
    body = " ".join(["Before"] * 30 + ["the", "study", "room", "is", "free"] + ["after"] * 30)
    texts = [_text("a", body)]

    ranked = rank_by_keywords(texts, parse_keyword_query('"study room"'), max_excerpt_chars=40)

    excerpt = ranked[0].match_excerpt
    assert "study room" in excerpt
    assert excerpt.startswith("...")
    assert excerpt.endswith("...")
    assert len(excerpt) <= 40


def test_the_excerpt_of_a_short_field_is_the_whole_field() -> None:
    texts = [_text("a", "a  free\nroom")]

    ranked = rank_by_keywords(texts, parse_keyword_query("room"), max_excerpt_chars=40)

    assert ranked[0].match_excerpt == "a free room"


@pytest.mark.parametrize("query", ["", "   ", "-room"])
def test_a_query_with_no_required_word_finds_nothing(query: str) -> None:
    assert _ranked_ids([_text("a", "a room")], query) == []


def test_a_word_before_the_last_matches_whole_words_only() -> None:
    texts = [_text("a", "a free bedroom"), _text("b", "free rooms"), _text("c", "a free room")]

    assert _ranked_ids(texts, "room free") == ["c"]


def test_the_last_word_finds_the_start_of_a_word_and_ranks_the_whole_word_first() -> None:
    texts = [
        _text("a", "a bedroom"),
        _text("b", "two rooms"),
        _text("c", "one room"),
        _text("d", "REQ-001"),
    ]

    assert _ranked_ids(texts, "room") == ["c", "b"]
    assert _ranked_ids(texts, "REQ-00") == ["d"]


def test_a_phrase_query_finds_its_words_in_order_with_or_without_accents() -> None:
    message = "Tôi phải chờ phòng học mỗi sáng."

    assert holds_keywords(message, phrase_query("phong hoc"))
    assert holds_keywords(message, phrase_query("CHỜ PHÒNG"))
    assert holds_keywords(message, phrase_query("phòng h"))
    assert not holds_keywords(message, phrase_query("học phòng"))
    assert not holds_keywords(message, phrase_query("  "))
