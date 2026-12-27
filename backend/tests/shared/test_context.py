"""What a model reads is written section by section, each within its budget."""

from __future__ import annotations

import json

import pytest

from khoailanggraph.shared.agents.context import (
    BuiltContext,
    ContextBuilder,
    ContextOverflowError,
    IndexOverflow,
    LatestOverflow,
    Overflow,
    Recipe,
    RefuseOverflow,
    Section,
    SectionChunk,
    SectionLimit,
    SectionRule,
    Stability,
)
from khoailanggraph.shared.agents.tokens import TokenEstimator
from khoailanggraph.shared.observability.tracing import OpenSpan, span
from khoailanggraph.shared.types.errors import ErrorCode
from support.traces import kept_spans, named

# One character is one token, so that a budget can be read off the text.
ONE_TO_ONE = TokenEstimator(1)
LATEST = LatestOverflow(lambda count: f"-{count}")
INDEX = IndexOverflow(lambda parts: ",".join(str(part.key) for part in parts))


def _section(
    *texts: str,
    budget: int | None = None,
    overflow: Overflow = LATEST,
    name: str = "notes",
    stability: Stability = Stability.STEP,
) -> Section:
    parts = [SectionChunk(text, key=f"K{number}") for number, text in enumerate(texts, start=1)]
    return Section(name, stability, parts, budget, overflow)


@pytest.mark.parametrize(
    ("chars_per_token", "text", "tokens"),
    [(4, "", 0), (4, "abcd", 1), (4, "abcde", 2), (2.5, "abcde", 2), (2.5, "abcdef", 3)],
)
def test_the_tokens_of_a_text_are_rounded_up(
    chars_per_token: float, text: str, tokens: int
) -> None:
    assert TokenEstimator(chars_per_token).tokens_in(text) == tokens


@pytest.mark.parametrize("chars_per_token", [1, 2.5, 3, 4.3])
def test_a_text_as_long_as_its_tokens_allow_stays_within_them(chars_per_token: float) -> None:
    estimator = TokenEstimator(chars_per_token)

    for tokens in range(20):
        assert estimator.tokens_in("x" * estimator.chars_in(tokens)) <= tokens


def test_a_token_holds_some_characters() -> None:
    with pytest.raises(ValueError, match="more than 0"):
        TokenEstimator(0)


@pytest.mark.parametrize("budget", [None, 7])
def test_a_section_within_its_budget_is_written_whole(budget: int | None) -> None:
    built = ContextBuilder(ONE_TO_ONE).build([_section("abc", "def", budget=budget)])

    assert built.texts == {"notes": "abc\ndef"}
    (record,) = built.records
    assert (record.source_keys, record.left_out, record.is_cut) == (("K1", "K2"), 0, False)
    assert record.tokens == built.tokens == 7


def test_the_latest_parts_stay_below_a_notice_of_what_is_left_out() -> None:
    built = ContextBuilder(ONE_TO_ONE).build([_section("aaaa", "bbbb", "cccc", budget=12)])

    assert built.texts["notes"] == "-1\nbbbb\ncccc"
    (record,) = built.records
    assert (record.source_keys, record.left_out, record.is_cut) == (("K2", "K3"), 1, False)


def test_the_last_part_alone_is_cut_when_it_is_too_long() -> None:
    built = ContextBuilder(ONE_TO_ONE).build([_section("aa", "bbbbbbbbbb", budget=10)])

    assert built.texts["notes"] == "-1\nbbbb..."
    (record,) = built.records
    assert (record.source_keys, record.left_out, record.is_cut) == (("K2",), 1, True)


def test_a_single_part_is_cut_without_a_notice() -> None:
    built = ContextBuilder(ONE_TO_ONE).build([_section("aaaaaaaaaa", budget=8)])

    assert built.texts["notes"] == "aaaaa..."


def test_a_list_of_what_there_is_takes_the_place_of_the_parts() -> None:
    built = ContextBuilder(ONE_TO_ONE).build([_section("aaaa", "bbbb", budget=6, overflow=INDEX)])

    assert built.texts["notes"] == "K1,K2"
    (record,) = built.records
    assert (record.source_keys, record.left_out) == ((), 2)


@pytest.mark.parametrize(
    ("overflow", "budget"),
    [(RefuseOverflow(), 8), (INDEX, 4), (LATEST, 5)],
    ids=["may not be shortened", "the list is too long", "no room below the notice"],
)
def test_a_section_that_cannot_fit_stops_the_step(overflow: Overflow, budget: int) -> None:
    with pytest.raises(ContextOverflowError, match="'notes' takes about 9 tokens") as raised:
        ContextBuilder(ONE_TO_ONE).build(
            [_section("aaaa", "bbbb", budget=budget, overflow=overflow)]
        )

    assert raised.value.code == ErrorCode.CONTEXT_OVERFLOW


@pytest.mark.parametrize("budget", range(6, 40))
def test_a_shortened_section_never_takes_more_than_its_budget(budget: int) -> None:
    estimator = TokenEstimator(2.5)
    texts = ["x" * length for length in (40, 3, 25, 60)]

    built = ContextBuilder(estimator).build([_section(*texts, budget=budget)])

    assert built.tokens <= budget


def test_what_changes_less_comes_first_and_the_rest_keeps_its_order() -> None:
    built = ContextBuilder(ONE_TO_ONE).build(
        [
            _section("t", name="turn", stability=Stability.TURN),
            _section("b", name="second", stability=Stability.STEP),
            _section("a", name="first", stability=Stability.STEP),
            _section("s", name="slow", stability=Stability.SLOW),
            _section("f", name="fixed", stability=Stability.FIXED),
        ]
    )

    assert list(built.texts) == ["fixed", "slow", "second", "first", "turn"]
    assert [record.name for record in built.records] == list(built.texts)


def test_two_sections_cannot_share_a_name() -> None:
    with pytest.raises(ValueError, match="two sections have the name 'notes'"):
        ContextBuilder(ONE_TO_ONE).build([_section("a"), _section("b")])


def _built() -> BuiltContext:
    return ContextBuilder(ONE_TO_ONE).build(
        [
            _section("f", name="fixed", stability=Stability.FIXED),
            _section("t", name="turn", stability=Stability.TURN),
        ]
    )


@pytest.mark.parametrize(
    "template",
    ["{{ fixed }} then {{ turn }}", "{{ fixed }} {{ other }} {{ turn }}", "{{ turn }}", ""],
)
def test_a_template_that_keeps_what_changes_less_first_is_accepted(template: str) -> None:
    _built().check_order(template)


def test_a_template_that_places_a_changing_section_first_is_refused() -> None:
    with pytest.raises(ValueError, match="places 'turn' \\(TURN\\) before 'fixed'"):
        _built().check_order("{{ turn }} then {{ fixed }}")


def test_the_open_span_records_what_each_section_became() -> None:
    sections = [_section("aaaa", "bbbb", "cccc", budget=12), _section("f", name="fixed")]

    with kept_spans() as spans:
        with span("step", {}, span_type=OpenSpan):
            ContextBuilder(ONE_TO_ONE).build(sections, "reader")
        event = named(spans, "step")[0].events[0]

    attributes = dict(event.attributes or {})
    assert event.name == "context"
    assert attributes["khoai.context.name"] == "reader"
    assert attributes["khoai.context.truncated"] is True
    records = json.loads(str(attributes["khoai.context.sections"]))
    assert [(record["name"], record["left_out"]) for record in records] == [
        ("notes", 1),
        ("fixed", 0),
    ]
    assert records[0]["source_keys"] == ["K2", "K3"]


def test_the_last_section_of_a_stability_is_where_the_stable_start_ends() -> None:
    built = ContextBuilder(ONE_TO_ONE).build(
        [
            _section("step", name="brief"),
            _section("plan", name="plan", stability=Stability.SLOW),
            _section("terms", name="terms", stability=Stability.SLOW),
        ]
    )

    assert built.last_section_of(Stability.SLOW) == "terms"
    assert built.last_section_of(Stability.TURN) is None


RECIPE = Recipe(
    "reader", {"plan": SectionRule(Stability.SLOW), "notes": SectionRule(Stability.STEP)}
)


def test_a_limit_gives_a_section_of_the_recipe_its_budget_and_overflow() -> None:
    limited = RECIPE.limited({"notes": SectionLimit(5, INDEX)})

    assert limited.sections["notes"] == SectionRule(Stability.STEP, 5, INDEX)
    assert limited.sections["plan"] == RECIPE.sections["plan"]


def test_a_limit_of_a_section_the_recipe_does_not_have_is_refused() -> None:
    with pytest.raises(ValueError, match="has no section \\['other'\\]"):
        RECIPE.limited({"other": SectionLimit(5, INDEX)})


def test_a_text_given_as_chunks_keeps_them_and_reads_as_their_lines() -> None:
    chunks = [SectionChunk("a", "K1", "Alpha"), SectionChunk("b", "K2", "Beta")]

    sections = RECIPE.sections_of({"plan": "the plan", "notes": chunks})
    built = ContextBuilder(ONE_TO_ONE).build(sections)

    assert sections[1].chunks == chunks
    assert built.texts == {"plan": "the plan", "notes": "a\nb"}


def test_no_chunks_read_as_an_empty_text() -> None:
    sections = RECIPE.sections_of({"plan": "", "notes": []})

    assert ContextBuilder(ONE_TO_ONE).build(sections).texts["notes"] == ""


def test_a_budget_is_above_zero() -> None:
    with pytest.raises(ValueError, match="above 0"):
        SectionLimit(0, INDEX)
