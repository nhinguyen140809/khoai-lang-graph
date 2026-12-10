"""A point says what it takes to pass, and the user's answer settles it: a choice either asks for
a change or closes the point, a value the user has to give is asked for with the choice and closes
the point once it is written, a point asked about twice blocks no more, nothing the user answered
is asked again, and the history keeps whose words led to a change.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from khoailanggraph.agents.requirements_engineering import ledger, nodes, points, review, rounds
from test_api_executor import API, _pending, _resume, app, client
from test_review_rounds import (
    _SPEED,
    _answer,
    _block,
    _Check,
    _is_remark,
    _issue,
    _next,
    _notes,
    _points,
    _run_of,
    _Scripted,
    _start,
    model,
)

if TYPE_CHECKING:
    from httpx import AsyncClient

__all__ = ["app", "client", "model"]

_CONDITION = "The requirement states the largest number of taps, or says it is counted later."
_ENTER = "Set the largest number of taps for one order"
_LATER = "Count the taps before the release and keep the requirement as it is"


def _taps(**more: Any) -> dict[str, Any]:
    return {
        **_issue(_SPEED, "high", "REQ-001"),
        "pass_condition": _CONDITION,
        "user_choices": [
            {"text": _ENTER, "effect": "change", "needs": "the number of taps"},
            {"text": _LATER, "effect": "accept"},
        ],
        **more,
    }


def _writes(model: _Scripted, words: str, from_pass: int) -> None:
    """From a pass on, the engineer writes `words` into the criteria of the first requirement."""
    plain = model.EngineerOutput

    def engineer(system: str, user: str, call_number: int) -> dict[str, Any]:
        draft = plain(system, user, call_number)
        if len(model.directives) >= from_pass:
            first = draft["requirements"][0]
            first["acceptance_criteria"] = [*first["acceptance_criteria"], words]
        return draft

    model.EngineerOutput = engineer  # type: ignore[method-assign]


def _choose(waiting: dict[str, Any], choice: str, text: str | None = None) -> dict[str, Any]:
    answer: dict[str, Any] = {"choice_keys": [choice]}
    if text is not None:
        answer["text"] = text
    return {_points(waiting)[_SPEED]["key"]: answer}


async def test_the_review_says_what_a_point_takes_and_asks_for_the_value(
    client: AsyncClient, model: _Scripted
) -> None:
    model.checks = [_Check([_taps()])]
    run_id = await _start(client)
    first = await _next(client, run_id)

    point = _points(first)[_SPEED]

    assert f"To pass: {_CONDITION}" in point["about"]["description"]
    enter, later, own, close = point["choices"]
    assert enter["requires_text"] is True
    assert enter["description"] == f"{_ENTER}. Type the number of taps."
    assert not later["requires_text"]
    assert later["keeps"] is True
    assert (own["key"], close["key"]) == ("other", "dismiss")
    refused = await _resume(
        client, run_id, first, option="not_ok", answers=_choose(first, "choice_1")
    )
    assert refused.status_code == 422, "the value cannot be left out"


async def test_a_choice_that_keeps_the_documents_closes_the_point(
    client: AsyncClient, model: _Scripted
) -> None:
    """The user decides the taps are counted later: the point is closed, no step is sent back to
    work, and the checks read the decision."""
    model.checks = [_Check([_taps()])]
    run_id = await _start(client)
    first = await _next(client, run_id)
    passes = len(model.directives)

    await _answer(client, run_id, first, option="ok", answers=_choose(first, "choice_2"))

    run = await _run_of(client, run_id)
    assert (run["status"], run["validation_status"]) == ("succeeded", "pass")
    assert len(model.directives) == passes
    assert f"My decision: {_LATER}. Close this point" in _block(model.read[-1], "decisions")


async def test_the_value_the_user_gave_closes_the_point_once_it_is_written(
    client: AsyncClient, model: _Scripted
) -> None:
    """The check keeps saying the point is open; the number the user typed is in the flagged
    requirement, which is a fact the code holds."""
    model.checks = [_Check([_taps()])]
    _writes(model, "An order takes at most 7 taps.", from_pass=3)
    run_id = await _start(client)
    first = await _next(client, run_id)

    await _answer(
        client, run_id, first, option="not_ok", answers=_choose(first, "choice_1", "7 taps")
    )
    again = await _next(client, run_id)

    assert _points(again) == {}
    assert "The value you gave (7) is now written in REQ-001" in await _notes(client, run_id)


async def test_a_point_answered_but_not_met_blocks_once_more_and_then_is_a_remark(
    client: AsyncClient, model: _Scripted
) -> None:
    model.change = {3: ("REQ-001",), 4: ("REQ-001",)}
    model.checks = [
        _Check([_taps()]),
        _Check(),
        _Check(),
        _Check(),
    ]
    run_id = await _start(client)
    first = await _next(client, run_id)

    await _answer(
        client, run_id, first, option="not_ok", answers=_choose(first, "choice_1", "7 taps")
    )
    second = await _next(client, run_id)

    point = _points(second)[_SPEED]
    assert not _is_remark(point)
    assert "You answered this, and the check still lists it." in point["about"]["description"]
    assert f"To pass: {_CONDITION}" in point["about"]["description"]

    await _answer(
        client, run_id, second, option="not_ok", answers=_choose(second, "choice_1", "7 taps")
    )
    third = await _next(client, run_id)

    point = _points(third)[_SPEED]
    assert _is_remark(point)
    assert "You asked for this change 2 times" in point["about"]["description"]
    assert "The check of the specification passed." in third["prompt"]
    passes = len(model.directives)
    await _answer(client, run_id, third, option="ok")
    run = await _run_of(client, run_id)
    assert (run["status"], run["validation_status"]) == ("succeeded", "pass")
    assert len(model.directives) == passes


async def test_a_later_check_cannot_ask_more_of_a_point(
    client: AsyncClient, model: _Scripted
) -> None:
    stricter = "The requirement also names who counts the taps."
    model.change = {3: ("REQ-001",)}
    model.checks = [
        _Check([_taps()]),
        _Check(),
        _Check([_taps(carries="VAL-002", pass_condition=stricter)]),
    ]
    run_id = await _start(client)
    first = await _next(client, run_id)
    assert _points(first)[_SPEED]["about"]["key"] == "VAL-002"

    await _answer(
        client, run_id, first, option="not_ok", answers=_choose(first, "choice_1", "7 taps")
    )
    again = await _next(client, run_id)

    description = _points(again)[_SPEED]["about"]["description"]
    assert f"To pass: {_CONDITION}" in description
    assert stricter not in description


async def test_the_engineer_does_not_ask_again_what_the_user_answered(
    client: AsyncClient, model: _Scripted
) -> None:
    model.checks = [_Check([_taps()])]
    run_id = await _start(client)
    first = await _next(client, run_id)
    key = _points(first)[_SPEED]["about"]["key"]
    question = {
        "key": "taps_again",
        "kind": "single_select",
        "prompt": "How many taps may an order take?",
        "choices": [{"key": "four", "label": "Four"}, {"key": "six", "label": "Six"}],
        "default_choice_keys": ["four"],
        "issue": key,
    }
    model.extra = {3: {"review": {"prompt": "Look.", "options": [], "questions": [question]}}}

    await _answer(
        client, run_id, first, option="not_ok", answers=_choose(first, "choice_1", "7 taps")
    )
    waiting = await _pending(client, run_id)

    assert waiting["node"] == "checkpoint_spec", "nothing was asked in between"
    assert "asks again about a point you answered" in await _notes(client, run_id)


@pytest.mark.parametrize("writes", [True, False], ids=["it changed the item", "it changed nothing"])
async def test_what_a_step_says_it_had_done_already_is_held_to_what_it_wrote(
    client: AsyncClient, model: _Scripted, writes: bool
) -> None:
    """An answer to a point reported as "already met" is the answer that changed the item when
    the pass changed it, so the history keeps the words; with nothing changed it answers nothing
    while the check still reports the point."""
    model.request_action = "already_met"
    if writes:
        model.change = {3: ("REQ-001",)}
    model.checks = [_Check([_taps()])]
    plain = model.EngineerOutput

    def engineer(system: str, user: str, call_number: int) -> dict[str, Any]:
        draft = plain(system, user, call_number)
        for entry in draft["requests"]:
            entry.update(items=["REQ-001"])
        return draft

    model.EngineerOutput = engineer  # type: ignore[method-assign]
    run_id = await _start(client)
    first = await _next(client, run_id)

    await _answer(
        client, run_id, first, option="not_ok", answers=_choose(first, "choice_1", "7 taps")
    )
    await _next(client, run_id)

    project = (await _run_of(client, run_id))["project_id"]
    listed = (await client.get(f"{API}/projects/{project}/artifacts")).json()["items"]
    spec = next(a for a in listed if a["kind"] == "requirement_specification")
    items = (await client.get(f"{API}/artifacts/{spec['id']}/items")).json()["items"]
    requirement = next(item for item in items if item["key"] == "REQ-001")
    history = (await client.get(f"{API}/items/{requirement['id']}/revisions")).json()["items"]
    words = [answer["words"] for entry in history for answer in entry["answers"]]
    thread = (await _run_of(client, run_id))["thread_id"]
    listed = await client.get(f"{API}/threads/{thread}/messages", params={"limit": 200})
    said = "\n".join(m["content"] for m in listed.json()["items"] if m["author"] == "agent")
    if writes:
        assert [w for w in words if "7 taps" in w], "the change is traced to the answer"
        assert "Applied:" in said
    else:
        assert words == []
        assert "Still open, the check still reports it" in said
        assert "Already met:" not in said


def test_a_request_says_which_point_it_answers() -> None:
    asked = "How should this be settled: Taps? My decision: Seven (7)"
    line = f"{asked} (point VAL-004, in REQ-001, REQ-002)"

    assert ledger.point_of(line) == ("VAL-004", frozenset({"REQ-001", "REQ-002"}))
    assert ledger.point_of("Which colour? Red (point AMB-001)") == ("AMB-001", frozenset())
    assert ledger.point_of("Add a dark mode (point of no return)") is None


@pytest.mark.parametrize(
    ("numbers", "before", "now", "written"),
    [
        (["7"], [], "at most 7 taps", True),
        (["7"], ["7"], "at most 7 taps", False),
        (["7", "2"], [], "at most 7 taps", False),
        (["7", "2"], [], "7 taps within 2 seconds", True),
        (["2.5"], [], "within 2,5 seconds", True),
        (["7"], [], "at most 70 taps", False),
        ([], [], "at most 7 taps", False),
    ],
)
def test_when_a_value_counts_as_written(
    numbers: list[str], before: list[str], now: str, written: bool
) -> None:
    awaited = {"numbers": numbers, "had": {"REQ-001": before}}

    assert (rounds.value_written(awaited, {"REQ-001": now}) == "REQ-001") is written
    assert rounds.value_written(awaited, {"REQ-002": now}) == "", "only a flagged item counts"


@pytest.mark.parametrize(
    ("held", "closed"), [([], True), (["7"], False)], ids=["a new value", "a value it held"]
)
def test_the_value_is_followed_into_the_item_that_replaced_the_flagged_one(
    held: list[str], closed: bool
) -> None:
    replacement: Any = {
        "key": "REQ-009",
        "content": {"statement": "An order takes at most 7 taps."},
        "links": [{"link_type": "supersedes", "targets": ["REQ-001"]}],
    }
    awaited = {"numbers": ["7"], "had": {"REQ-001": held}}

    followed = nodes._followed(awaited, [replacement])
    texts = {"REQ-009": rounds.words_of(replacement["content"])}

    assert (rounds.value_written(followed, texts) == "REQ-009") is closed


def test_a_reason_is_not_where_a_value_is_written() -> None:
    content = {"statement": "Orders are quick.", "rationale": "You said 7 taps."}

    assert rounds.numbers_in(rounds.words_of(content)) == frozenset()


def test_a_point_asked_about_twice_blocks_no_more() -> None:
    look = rounds.Look(final=False, full_spec=True, full_backlog=False)

    assert rounds.blocks(rounds.Point("high", blocked=True, answered=1), look)
    assert not rounds.blocks(rounds.Point("high", blocked=True, answered=2), look)
    assert rounds.blocks(rounds.Point("high", certain=True, answered=2), look)


def test_a_run_saved_with_plain_choices_still_offers_them() -> None:
    issue = {"key": "VAL-001", "content": {"title": "T", "severity": "high"}, "links": []}

    [question] = points.report_points([issue], "en", {"VAL-001": ["Two seconds", "Five seconds"]})

    first = question["choices"][0]
    assert (first["label"], first["requires_text"]) == ("Two seconds", False)
    assert first["says"] == "My decision: Two seconds"


def test_a_question_about_an_unclear_point_is_the_one_the_analyst_asks() -> None:
    asked = review.open_point_question(
        "AMB-006",
        "How many taps the till needs",
        ["The owner", "The staff"],
        "en",
        asked="Who should count the taps of the current till?",
    )
    untold = review.open_point_question("AMB-007", "Opening hours", [], "en")

    assert asked["prompt"] == "Who should count the taps of the current till?"
    assert untold["prompt"] == "How should this be settled: Opening hours?"


async def test_the_check_is_told_what_the_analysis_settled(
    client: AsyncClient, model: _Scripted
) -> None:
    settles = {"ambiguity": "AMB-001", "resolution": "A booking takes under one minute."}
    model.extra = {1: {"resolutions": [{**settles, "user_words": None}]}}
    run_id = await _start(client)
    await _next(client, run_id)

    settled = _block(model.read[0], "settled")
    assert "A booking takes under one minute." in settled
    assert "AMB-001" not in _block(model.read[0], "open_issues")
