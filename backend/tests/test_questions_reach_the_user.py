"""The questions of the agents reach the user, and the user sets how large the research is."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering import nodes, scale
from khoailanggraph.agents.requirements_engineering.outputs import ScaleDraft
from support.fake_data import DemoData
from test_api_executor import API, _pending, _resume, _send, _thread, app, client
from test_step_requests import _said

if TYPE_CHECKING:
    from collections.abc import Iterator

    from httpx import AsyncClient

__all__ = ["app", "client"]

# The reviews a user picks in the web app, which offers no checkpoint of questions.
REVIEWS = ["checkpoint_analysis", "checkpoint_personas", "checkpoint_spec"]


class _Proposing(DemoData):
    """A planner that has no question of its own and proposes a research of five and four."""

    def __init__(self) -> None:
        super().__init__()
        self.personas_wanted: list[str] = []
        self.route_to_personas = False

    def IntentDirectiveOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        routed = dict(DemoData.IntentDirectiveOutput(system, user, call_number))
        if self.route_to_personas:
            routed["target_node"] = "persona_generator"
        return routed

    def PlannerQuestionsOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        draft = dict(DemoData.PlannerQuestionsOutput(system, user, call_number))
        draft["scale"] = {"personas": 5, "sources": 4, "reason": "Five kinds of people."}
        return draft

    def GeneratorOutputV2(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        wanted = user.rsplit("<target_personas_num>", 1)[-1].split("</", 1)[0]
        self.personas_wanted.append(wanted.strip())
        return dict(DemoData.GeneratorOutputV2(system, user, call_number))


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
    assert labels[0] == "5 interviewees, 4 documents (suggested)"
    assert labels[1] == "3 interviewees, 3 documents"
    said = await _said(client, thread_id)
    assert "please confirm how large the research should be" in said
    assert "nothing to ask" not in said


@pytest.mark.parametrize(
    ("answer", "personas"),
    [
        (None, "5"),
        ({"choice_keys": ["p3_s3"]}, "3"),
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
        ("25 people", (10, 4)),
        ("as you like", (5, 4)),
    ],
)
def test_the_words_of_the_user_are_read_as_numbers(text: str, expected: tuple[int, int]) -> None:
    proposal = ScaleDraft(personas=5, sources=4, reason="Five kinds of people.")
    asked = scale.question(proposal, (3, 3), 6, "en")

    found = scale.chosen(asked, {"choice_keys": ["other"], "text": text})

    assert (found["personas"], found["sources"]) == expected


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
