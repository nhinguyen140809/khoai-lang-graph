"""Every request of the user gets an answer that the code holds to what the pass changed."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import patch

import pytest

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering import ledger, nodes, review
from khoailanggraph.agents.requirements_engineering.outputs import RequestAnswerDraft
from support.api_helpers import TASK
from support.fake_data import DemoData
from test_api_executor import API, _pending, _resume, _send, _thread, app, client

if TYPE_CHECKING:
    from collections.abc import Iterator

    from httpx import AsyncClient

__all__ = ["app", "client"]

_ASKS = "Add offline reading."


def _block(prompt: str, tag: str) -> str:
    found = re.findall(rf"<{tag}>\n(.*?)\n?</{tag}>", prompt, flags=re.DOTALL)
    return str(found[-1]) if found else ""


class _Answering(DemoData):
    """The scripted model, whose engineer answers every request listed to it as a test says, and
    whose router sends a later message where a test says."""

    def __init__(self) -> None:
        super().__init__()
        self.directives: list[str] = []
        self.answer: dict[str, Any] | None = None
        self.passes = 0
        self.target = "requirement_engineer"

    def IntentDirectiveOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        routed = dict(DemoData.IntentDirectiveOutput(system, user, call_number))
        if TASK not in _block(user, "messages"):
            routed["instruction"] = _ASKS
            routed["target_node"] = self.target
        return routed

    def EngineerOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.passes += 1
        directive = _block(user, "directive")
        self.directives.append(directive)
        draft = dict(DemoData.EngineerOutput(system, user, min(self.passes, 2)))
        if self.answer is not None:
            listed = re.findall(r"^\[([A-Z]-[\d-]+)\]", directive, flags=re.MULTILINE)
            draft["requests"] = [{"request": key, **self.answer} for key in listed]
        return draft


@pytest.fixture
def model() -> Iterator[_Answering]:
    data = _Answering()
    llm_factory.reset_model_cache()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        yield data
    llm_factory.reset_model_cache()


async def _said(client: AsyncClient, thread_id: str) -> str:
    listed = await client.get(f"{API}/threads/{thread_id}/messages", params={"limit": 200})
    return "\n".join(m["content"] for m in listed.json()["items"] if m["author"] == "agent")


async def _ask_at_the_review(client: AsyncClient) -> tuple[str, str]:
    """A run in which the user asks for a change at the first review of the specification."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_spec"]))["run"]
    first = await _pending(client, run["id"])
    answered = await _resume(client, run["id"], first, option="not_ok", feedback=_ASKS)
    assert answered.status_code == 202, answered.text
    second = await _pending(client, run["id"])
    again = await _resume(client, run["id"], second, option="not_ok", feedback="Shorten it.")
    assert again.status_code == 202, again.text
    return thread_id, run["id"]


async def _finish(client: AsyncClient, run_id: str) -> None:
    while (await client.get(f"{API}/runs/{run_id}")).json()["status"] == "interrupted":
        review_now = await _pending(client, run_id)
        assert (await _resume(client, run_id, review_now, option="ok")).status_code == 202


async def test_a_request_that_the_pass_carried_out_is_told_and_not_asked_again(
    client: AsyncClient, model: _Answering
) -> None:
    model.answer = {"action": "declined", "note": "It is a later release."}

    thread_id, run_id = await _ask_at_the_review(client)
    await _finish(client, run_id)

    # The first pass, the repair of the check, the pass that asks and the one after it.
    assert f"] {_ASKS}" in model.directives[2]
    said = await _said(client, thread_id)
    assert f'- Not applied: "{_ASKS}". It is a later release.' in said
    assert all(f"] {_ASKS}" not in directive for directive in model.directives[3:])
    assert "Not confirmed as done" not in said


async def test_a_claim_that_nothing_backs_leaves_the_request_open_and_the_run_says_so(
    client: AsyncClient, model: _Answering
) -> None:
    model.answer = {"action": "applied", "items": ["REQ-999"], "note": "Done."}

    thread_id, run_id = await _ask_at_the_review(client)
    await _finish(client, run_id)

    said = await _said(client, thread_id)
    assert "Still open, said to be applied, but nothing it names changed" in said
    assert len(model.directives) == 4
    assert all(f"] {_ASKS}" in directive for directive in model.directives[2:])
    assert f"Not confirmed as done:\n- {_ASKS}" in said


async def test_a_request_without_an_answer_is_said_to_have_none(
    client: AsyncClient, model: _Answering
) -> None:
    thread_id, _run_id = await _ask_at_the_review(client)

    assert f'- Not answered: "{_ASKS}".' in await _said(client, thread_id)


async def test_a_message_does_not_skip_the_work_that_was_about_to_be_done(
    client: AsyncClient, model: _Answering
) -> None:
    """The review sent the specification back; a message routed to the backlog meanwhile used to
    jump past that work."""
    model.target = "backlog_manager"
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_spec"]))["run"]
    first = await _pending(client, run["id"])
    await client.post(f"{API}/threads/{thread_id}/messages", json={"content": "Offline."})

    await _resume(client, run["id"], first, option="not_ok", feedback="Shorten the purpose.")

    steps = (await client.get(f"{API}/runs/{run['id']}/steps", params={"limit": 200})).json()
    nodes_run = [step["node"] for step in steps["items"]]
    routed = len(nodes_run) - 1 - nodes_run[::-1].index("intent_router")
    assert nodes_run[routed + 1] == "requirement_engineer", nodes_run
    assert _ASKS in model.directives[-1]


async def test_a_retry_from_an_earlier_step_keeps_what_was_asked_after_it(
    client: AsyncClient, model: _Answering
) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_spec"]))["run"]
    first = await _pending(client, run["id"])
    await client.post(f"{API}/threads/{thread_id}/messages", json={"content": "Offline."})
    await _resume(client, run["id"], first, option="ok")
    await _finish(client, run["id"])
    steps = (await client.get(f"{API}/runs/{run['id']}/steps", params={"limit": 200})).json()
    engineer = next(s for s in steps["items"] if s["node"] == "requirement_engineer")
    model.directives.clear()

    retry = await client.post(
        f"{API}/runs/{run['id']}/retry", json={"from_step_id": engineer["id"]}
    )

    assert retry.status_code == 202, retry.text
    assert _ASKS in model.directives[0]


def _answer(key: str, action: str, **fields: Any) -> RequestAnswerDraft:
    return RequestAnswerDraft.model_validate(
        {"request": key, "action": action, "note": fields.pop("note", "Why."), **fields}
    )


def test_an_answer_settles_a_request_only_when_it_holds() -> None:
    asked = [ledger.Request(f"M-{n}", f"Request {n}", (f"M-{n}",)) for n in range(1, 8)]

    settled, said = ledger.judge(
        [
            _answer("M-1", "applied", items=["REQ-001"]),
            _answer("M-2", "applied", items=["REQ-002"]),  # that one did not change
            _answer("M-3", "applied", frame=True),
            _answer("M-4", "already_met", items=["REQ-002"]),
            _answer("M-5", "already_met"),  # names nothing
            _answer("M-6", "declined", note=""),  # no reason
        ],  # M-7 has no answer
        asked,
        changed={"REQ-001"},
        standing={"REQ-001", "REQ-002"},
        frame_changed=True,
    )

    assert sorted(settled) == ["M-1", "M-3", "M-4"]
    assert len(said) == 7


def test_the_requests_of_a_run_are_the_words_of_the_user_about_the_specification() -> None:
    outcomes = [
        {"node": "ask_personas", "feedback": "- Who? Students", "automatic": False},
        {
            "node": "ask_analysis",
            "feedback": f"{review.ANSWERS_HEADING}\n- Where should it play? Inside",
            "automatic": False,
        },
        {"node": "checkpoint_spec", "feedback": "Drop the games.", "automatic": False},
        {"node": "ask_spec", "feedback": "- Taken by itself? Yes", "automatic": True},
        {"node": "checkpoint_spec", "feedback": "Drop the games.", "automatic": False},
    ]

    found = ledger.requests_of(outcomes, [("requirement_engineer", "Work offline.")])
    waiting = ledger.open_requests(found, {})
    again = ledger.open_requests(found, {"R-3": {"action": "applied", "note": ""}})

    assert [entry.text for entry in waiting] == [
        "Work offline.",
        "- Who? Students",
        "Where should it play? Inside",
        "Drop the games.",
    ]
    assert waiting[-1].keys == ("R-3", "R-5")
    assert "Drop the games." in [entry.text for entry in again], "said again, asked again"


def test_a_rework_held_to_the_issues_still_changes_what_a_request_needs() -> None:
    class _Draft:
        def __init__(self, ref: str) -> None:
            self.ref = ref
            self.supersedes: list[str] = []

        def model_dump(self, **_kwargs: Any) -> dict[str, Any]:
            return {"statement": "new"}

    class _Quiet:
        def add_notes(self, notes: Any) -> None:
            return None

    current = {key: {"content": {"statement": "old"}} for key in ("REQ-001", "REQ-002")}
    draft = type("D", (), {})()
    draft.requirements = [_Draft("REQ-001"), _Draft("REQ-002")]

    nodes._hold_to_the_flagged(cast("Any", _Quiet()), draft, [], current, {"REQ-002"})

    assert [entry.ref for entry in draft.requirements] == ["REQ-002"]


def test_the_router_stops_at_the_step_that_was_about_to_run() -> None:
    assert nodes._not_past("backlog_manager", "requirement_engineer") == "requirement_engineer"
    assert nodes._not_past("requirement_engineer", "persona_agent") == "interviewer"
    assert nodes._not_past("analyst", "backlog_manager") == "analyst"
    assert nodes._not_past("backlog_manager", "validator") == "backlog_manager"
    assert nodes._not_past("backlog_manager", "") == "backlog_manager"
