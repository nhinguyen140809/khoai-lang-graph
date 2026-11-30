"""The questions of the agents reach the user, and the user sets how large the research is."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import patch

import pytest

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering import nodes, scale
from khoailanggraph.agents.requirements_engineering.outputs import ScaleDraft
from support.fake_data import DemoData
from support.in_memory_sinks import InMemoryArtifactSink
from test_api_executor import API, _pending, _resume, _send, _thread, app, client
from test_step_requests import _said

if TYPE_CHECKING:
    from collections.abc import Iterator

    from httpx import AsyncClient

    from khoailanggraph.agents.requirements_engineering.ports import ItemRecord

__all__ = ["app", "client"]

# The reviews a user picks in the web app, which offers no checkpoint of questions.
REVIEWS = ["checkpoint_analysis", "checkpoint_personas", "checkpoint_spec"]


def _proposal(*views: int, sources: int = 4) -> dict[str, Any]:
    """A proposal of the planner with one kind of person for each number, with that many views."""
    return {
        "groups": [
            {"stakeholder": f"Kind {kind}", "viewpoints": [f"view {n}" for n in range(count)]}
            for kind, count in enumerate(views, start=1)
        ],
        "sources": sources,
    }


class _Proposing(DemoData):
    """A planner that has no question of its own and proposes two kinds of people, one with
    three views and one with two, and four documents."""

    def __init__(self) -> None:
        super().__init__()
        self.personas_wanted: list[str] = []
        self.route_to_personas = False
        self.repeats_a_view = False

    def IntentDirectiveOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        routed = dict(DemoData.IntentDirectiveOutput(system, user, call_number))
        if self.route_to_personas:
            routed["target_node"] = "persona_generator"
        return routed

    def PlannerQuestionsOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        draft = dict(DemoData.PlannerQuestionsOutput(system, user, call_number))
        draft["scale"] = _proposal(3, 2)
        return draft

    def GeneratorOutputV2(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        wanted = user.rsplit("<target_personas_num>", 1)[-1].split("</", 1)[0]
        self.personas_wanted.append(wanted.strip())
        drafted = dict(DemoData.GeneratorOutputV2(system, user, call_number))
        if self.repeats_a_view:
            again = {**drafted["personas"][0], "ref": "P9", "name": "Echo"}
            drafted["personas"] = [*drafted["personas"], again]
        return drafted


@pytest.fixture
def model() -> Iterator[_Proposing]:
    data = _Proposing()
    llm_factory.reset_model_cache()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        yield data
    llm_factory.reset_model_cache()


async def _until_the_personas(client: AsyncClient, run_id: str) -> None:
    review = await _pending(client, run_id)
    while review["node"] != "checkpoint_personas":
        assert (await _resume(client, run_id, review, option=None)).status_code == 202
        review = await _pending(client, run_id)


async def test_a_run_that_stops_at_reviews_asks_about_the_size_of_the_research(
    client: AsyncClient, model: _Proposing
) -> None:
    thread_id = await _thread(client)
    run_id = (await _send(client, thread_id, REVIEWS))["run"]["id"]

    review = await _pending(client, run_id)

    assert review["node"] == "checkpoint_plan"
    asked = next(q for q in review["questions"] if q["key"] == scale.QUESTION_KEY)
    labels = [choice["label"] for choice in asked["choices"]]
    assert labels[0] == "Up to 5 interviewees, 4 documents (suggested)"
    assert labels[1] == "Up to 2 interviewees, 4 documents", "one person for each kind"
    assert "Kind 1 3, Kind 2 2" in asked["choices"][0]["description"]
    said = await _said(client, thread_id)
    assert "please confirm how large the research should be" in said
    assert "nothing to ask" not in said


@pytest.mark.parametrize(
    ("answer", "personas"),
    [
        (None, "5"),
        ({"choice_keys": ["p2_s4"]}, "2"),
        ({"choice_keys": ["other"], "text": "7 documents and 2 people"}, "2"),
    ],
)
async def test_the_run_makes_what_the_user_confirmed(
    client: AsyncClient, model: _Proposing, answer: dict[str, Any] | None, personas: str
) -> None:
    thread_id = await _thread(client)
    run_id = (await _send(client, thread_id, REVIEWS))["run"]["id"]
    review = await _pending(client, run_id)
    body: dict[str, Any] = {"interrupt_id": review["id"]}
    if answer:
        body["answers"] = {scale.QUESTION_KEY: answer}

    assert (await client.post(f"{API}/runs/{run_id}/resume", json=body)).status_code == 202
    await _until_the_personas(client, run_id)

    assert model.personas_wanted == [personas]


async def test_numbers_of_the_settings_stand_unasked(
    client: AsyncClient, model: _Proposing
) -> None:
    thread_id = await _thread(client)
    sent = await client.post(
        f"{API}/threads/{thread_id}/messages",
        json={
            "content": "A booking app for a library.",
            "run_config": {
                "review_checkpoints": REVIEWS,
                "parameters": {"target_personas_num": 2},
            },
        },
    )
    run_id = str(sent.json()["message"]["run_id"])

    review = await _pending(client, run_id)

    assert all(q["key"] != scale.QUESTION_KEY for q in review["questions"])


async def test_a_run_that_stops_at_nothing_asks_nothing(
    client: AsyncClient, model: _Proposing
) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, []))["run"]

    assert (await client.get(f"{API}/runs/{run['id']}")).json()["status"] == "succeeded"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("6 người và 8 tài liệu", (6, 8)),
        ("8 sources, 6 users", (6, 8)),
        ("4 and 2", (4, 2)),
        ("25 people", (15, 4)),
        ("12 people, 25 documents", (12, 10)),
        ("14 and 40", (14, 10)),
        ("as you like", (5, 4)),
    ],
)
def test_the_words_of_the_user_are_read_as_numbers(text: str, expected: tuple[int, int]) -> None:
    asked = scale.question(ScaleDraft.model_validate(_proposal(3, 2)), 6, "en")

    found = scale.chosen(asked, {"choice_keys": ["other"], "text": text})

    assert (found["personas"], found["sources"]) == expected


@pytest.mark.parametrize(
    ("views", "counted"),
    [
        ((1, 1), [2, 2]),
        ((2, 3, 6), [2, 3, 3]),
        # Past the most a run interviews, every kind keeps a view before one takes a third.
        ((3, 3, 3, 3, 3, 3), [3, 3, 3, 2, 2, 2]),
        ((3,) * 9, [2] * 6 + [1] * 3),
    ],
)
def test_the_interviewees_are_counted_from_the_views(
    views: tuple[int, ...], counted: list[int]
) -> None:
    groups = ScaleDraft.model_validate(_proposal(*views)).groups

    found = [count for _, count in scale.views_of(groups)]

    assert found == counted
    assert sum(found) <= scale.MOST_PEOPLE


def test_there_is_a_document_for_each_kind_of_person_at_the_least() -> None:
    proposal = ScaleDraft.model_validate(_proposal(2, 2, 2, 2, 2, sources=2))

    asked = scale.question(proposal, 6, "en")

    assert asked["default_answer"]["choice_keys"] == ["p10_s5"]


def test_the_user_is_told_which_kinds_are_heard_from_one_side() -> None:
    sink = InMemoryArtifactSink()
    items = [{"kind": "persona", "content": {"stakeholder_type": kind}} for kind in ("A", "A", "B")]

    nodes._report_unheard_views(sink, ["A", "B", "C"], cast("list[ItemRecord]", items), "en")

    (said,) = sink.reports
    assert "speak for: B (1), C (none)." in str(said["content"])


async def test_a_run_keeps_one_voice_for_each_view_and_says_who_is_heard_once(
    client: AsyncClient, model: _Proposing
) -> None:
    model.repeats_a_view = True
    thread_id = await _thread(client)
    run_id = (await _send(client, thread_id, REVIEWS))["run"]["id"]

    await _until_the_personas(client, run_id)

    steps = (await client.get(f"{API}/runs/{run_id}/steps")).json()["items"]
    noted = [note["text"] for step in steps for note in step["notes"]]
    assert any(text.startswith("Echo was left out: no observation") for text in noted)
    assert "Fewer than two interviewees speak for:" in await _said(client, thread_id)


def _drafted(name: str, *observations: str, kind: str = "A") -> Any:
    return SimpleNamespace(
        name=name,
        stakeholder_type=kind,
        grounded_in=list(observations),
        evidence=[SimpleNamespace(observation=key) for key in observations],
    )


@pytest.mark.parametrize(
    ("first_pass", "kept"),
    [(True, ["Ana", "Cy", "Dee", "Eve", "Gil"]), (False, list("ABCDEFG"))],
)
def test_an_interviewee_has_a_view_no_other_one_has(first_pass: bool, kept: list[str]) -> None:
    sink = InMemoryArtifactSink()
    drafts = [
        _drafted("Ana", "OBS-001", "OBS-002"),
        _drafted("Bo", "OBS-001"),
        _drafted("Cy", "OBS-002", "OBS-003"),
        # Nothing mined stands behind this one, so the check of the evidence deals with it.
        _drafted("Dee", "OBS-009"),
        # A kind outside the plan is not written, and takes no view from the next one.
        _drafted("Eve", "OBS-004", kind="Outsider"),
        _drafted("Fay", "OBS-002", "OBS-001"),
        _drafted("Gil", "OBS-004"),
    ]
    if not first_pass:
        for draft, name in zip(drafts, "ABCDEFG", strict=True):
            draft.name = name
    mined = {f"OBS-00{number}" for number in range(1, 5)}

    found = nodes._with_views_of_their_own(sink, drafts, mined, ["A"], first_pass=first_pass)

    assert [draft.name for draft in found] == kept
    assert len(sink.notes) == (2 if first_pass else 0)


@pytest.mark.parametrize(
    ("node", "reviews", "pauses"),
    [
        ("ask_analysis", ["checkpoint_analysis"], True),
        ("ask_personas", ["checkpoint_analysis"], False),
        ("checkpoint_plan", ["checkpoint_spec"], True),
        ("ask_message", ["checkpoint_personas"], True),
        ("checkpoint_plan", [], False),
        ("checkpoint_spec", ["checkpoint_analysis"], False),
    ],
)
def test_the_questions_follow_the_reviews_the_user_picked(
    node: str, reviews: list[str], pauses: bool
) -> None:
    assert nodes._pauses_at(node, reviews) is pauses


async def test_numbers_set_later_replace_the_ones_confirmed_before(
    client: AsyncClient, model: _Proposing
) -> None:
    thread_id = await _thread(client)
    first = (await _send(client, thread_id, REVIEWS))["run"]["id"]
    review = await _pending(client, first)
    assert (await _resume(client, first, review)).status_code == 202
    await _until_the_personas(client, first)
    review = await _pending(client, first)
    assert (await _resume(client, first, review, option="approve")).status_code == 202
    while (await client.get(f"{API}/runs/{first}")).json()["status"] == "interrupted":
        waiting = await _pending(client, first)
        option = next((o["key"] for o in waiting["options"] if o["approves"]), None)
        assert (await _resume(client, first, waiting, option=option)).status_code == 202
    model.route_to_personas = True

    sent = await client.post(
        f"{API}/threads/{thread_id}/messages",
        json={
            "content": "Make the interviewees again.",
            "run_config": {"review_checkpoints": [], "parameters": {"target_personas_num": 2}},
        },
    )

    assert sent.status_code == 201, sent.text
    assert model.personas_wanted == ["5", "2"]
