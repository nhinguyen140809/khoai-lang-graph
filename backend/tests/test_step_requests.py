"""Every step that a request of the user goes to answers it, and the backlog manager can take an
item out."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest

import khoailanggraph.llm.factory as llm_factory
from support.api_helpers import TASK
from support.fake_data import DemoData
from test_api_executor import (
    API,
    _pending,
    _pending_review,
    _resume,
    _send,
    _thread,
    app,
    client,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from httpx import AsyncClient

__all__ = ["app", "client"]

_ASKS = "Remove the story that filters mentors."
# A second story for a requirement that already has one, so that it may be taken out.
_EXTRA = "Filter mentors"


def _block(prompt: str, tag: str) -> str:
    found = re.findall(rf"<{tag}>\n(.*?)\n?</{tag}>", prompt, flags=re.DOTALL)
    return str(found[-1]) if found else ""


def _listed(directive: str) -> list[str]:
    return re.findall(r"^\[([A-Z]-[\d-]+)\]", directive, flags=re.MULTILINE)


def _renumbered(text: str, prefix: str, prompt: str) -> str:
    """The keys of `text` moved up to where the keys that the prompt shows begin."""
    seen = [int(number) for number in re.findall(rf"{prefix}-(\d+)", prompt)]
    shift = min(seen, default=1) - 1

    def moved(found: re.Match[str]) -> str:
        return f"{prefix}-{int(found[1]) + shift:03d}"

    return re.sub(rf"{prefix}-(\d+)", moved, text)


class _Model(DemoData):
    """The scripted model: a router that sends a later message where a test says, steps that
    answer the requests listed to them as a test says, and a backlog manager with one story more
    than the requirements need, which it takes out when a test says."""

    def __init__(self) -> None:
        super().__init__()
        self.target = "backlog_manager"
        self.instruction = _ASKS
        # The answer of each step by the schema it writes; none for a step that stays silent.
        self.answers: dict[str, dict[str, Any]] = {}
        self.directives: dict[str, list[str]] = {}
        self.withdraw = ""
        self.quote: str | None = _ASKS
        self.stories: list[dict[str, Any]] = []
        self.listed_backlog: list[str] = []
        self.decisions: list[str] = []

    def _step(self, schema: str, draft: dict[str, Any], user: str) -> dict[str, Any]:
        directive = _block(user, "directive")
        self.directives.setdefault(schema, []).append(directive)
        if schema in self.answers:
            draft["requests"] = [
                {"request": key, **self.answers[schema]} for key in _listed(directive)
            ]
        return draft

    def IntentDirectiveOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        routed = dict(DemoData.IntentDirectiveOutput(system, user, call_number))
        self.listed_backlog.append(_block(user, "backlog"))
        if TASK not in _block(user, "messages"):
            routed["instruction"] = self.instruction
            routed["target_node"] = self.target
        return routed

    def PlannerOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        return self._step("planner", dict(DemoData.PlannerOutput(system, user, call_number)), user)

    def GeneratorOutputV2(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        # The scripted answer cites the observations of a first research by their keys; a later
        # research gives its own, in the same order.
        text = json.dumps(DemoData.GeneratorOutputV2(system, user, call_number))
        for prefix in ("OBS", "SRC"):
            text = _renumbered(text, prefix, user)
        return self._step("personas", json.loads(text), user)

    def AnalystOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        return self._step("analyst", dict(DemoData.AnalystOutput(system, user, call_number)), user)

    def EngineerOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        return self._step(
            "engineer", dict(DemoData.EngineerOutput(system, user, min(call_number, 2))), user
        )

    def ValidatorOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.decisions.append(_block(user, "decisions"))
        return dict(DemoData.ValidatorOutput(system, user, call_number))

    def BacklogOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        draft = dict(DemoData.BacklogOutput(system, user, 1))
        if not self.stories:
            first = draft["items"][0]
            extra = {**first, "ref": "US-9", "title": _EXTRA, "depends_on": []}
            self.stories = [*draft["items"], extra]
        draft["items"] = list(self.stories)
        current = _block(user, "current_backlog")
        if self.withdraw:
            keys = {
                str(entry["title"]): str(entry["key"])
                for entry in (json.loads(line) for line in current.splitlines() if "{" in line)
            }
            key = keys.get(self.withdraw)
            draft["items"] = []
            if key is not None:
                draft["withdrawn"] = [
                    {"item": key, "reason": "Not wanted.", "asked_by_user": self.quote}
                ]
                if "backlog" in self.answers:
                    self.answers["backlog"]["items"] = [key]
        return self._step("backlog", draft, user)


@pytest.fixture
def model() -> Iterator[_Model]:
    data = _Model()
    llm_factory.reset_model_cache()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        yield data
    llm_factory.reset_model_cache()


async def _said(client: AsyncClient, thread_id: str) -> str:
    listed = await client.get(f"{API}/threads/{thread_id}/messages", params={"limit": 200})
    return "\n".join(m["content"] for m in listed.json()["items"] if m["author"] == "agent")


async def _notes(client: AsyncClient, run_id: str) -> str:
    steps = (await client.get(f"{API}/runs/{run_id}/steps", params={"limit": 200})).json()
    return "\n".join(note["text"] for step in steps["items"] for note in step.get("notes", []))


async def _stories(client: AsyncClient, run_id: str) -> dict[str, list[str]]:
    """The review status of every backlog item, by title."""
    run = (await client.get(f"{API}/runs/{run_id}")).json()
    listed = await client.get(f"{API}/projects/{run['project_id']}/items", params={"limit": 200})
    found: dict[str, list[str]] = {}
    for item in listed.json()["items"]:
        if item["kind"] == "backlog_item":
            found.setdefault(item["content"]["title"], []).append(item["review_status"])
    return found


async def _project(client: AsyncClient) -> str:
    """A thread whose first run has written every document."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, []))["run"]
    assert (await client.get(f"{API}/runs/{run['id']}")).json()["status"] == "succeeded"
    return thread_id


async def _ask(client: AsyncClient, thread_id: str, typed: str = "Please.") -> str:
    """A later message of the user; the run it starts, ended."""
    sent = await client.post(
        f"{API}/threads/{thread_id}/messages",
        json={"content": typed, "run_config": {"review_checkpoints": []}},
    )
    assert sent.status_code in {201, 202}, sent.text
    run_id = str(sent.json()["message"]["run_id"])
    run = (await client.get(f"{API}/runs/{run_id}")).json()
    assert run["status"] == "succeeded", run["error"]
    return run_id


async def test_a_story_the_user_asks_to_remove_is_taken_out_and_stays_out(
    client: AsyncClient, model: _Model
) -> None:
    thread_id = await _project(client)
    model.withdraw = _EXTRA
    model.answers["backlog"] = {"action": "applied", "note": "Taken out."}

    run_id = await _ask(client, thread_id, _ASKS)

    assert (await _stories(client, run_id))[_EXTRA] == ["superseded"]
    notes = await _notes(client, run_id)
    assert f"{_EXTRA}: taken out of the backlog. Not wanted." in notes
    assert f'{_EXTRA} was taken out on your words: "{_ASKS}"' in notes
    assert f'Applied: "{_ASKS}". Taken out.' in await _said(client, thread_id)

    model.withdraw = ""
    model.answers.clear()
    model.instruction = "Sharpen the stories."
    again = await _ask(client, thread_id)

    assert (await _stories(client, again))[_EXTRA] == ["superseded"]
    assert f"{_EXTRA} was taken out earlier" in await _notes(client, again)
    assert _EXTRA in model.directives["backlog"][-1]


async def test_the_only_story_of_a_requirement_is_kept_and_the_user_is_told_why(
    client: AsyncClient, model: _Model
) -> None:
    thread_id = await _project(client)
    model.withdraw = "Book a mentor session"
    model.answers["backlog"] = {"action": "applied", "note": "Taken out."}

    run_id = await _ask(client, thread_id, _ASKS)

    assert "superseded" not in (await _stories(client, run_id))["Book a mentor session"]
    notes = await _notes(client, run_id)
    assert "was not taken out: it is the only item that implements REQ-002" in notes
    said = await _said(client, thread_id)
    assert f'Still open, said to be applied, but nothing it names changed: "{_ASKS}"' in said
    assert f"Not confirmed as done:\n- {_ASKS}" in said


async def test_a_story_is_not_taken_out_without_words_of_the_user(
    client: AsyncClient, model: _Model
) -> None:
    thread_id = await _project(client)
    model.withdraw = _EXTRA
    model.quote = "words nobody said"

    run_id = await _ask(client, thread_id)

    assert "superseded" not in (await _stories(client, run_id))[_EXTRA]
    assert "it quotes no words of the user" in await _notes(client, run_id)


@pytest.mark.parametrize(
    ("target", "step"),
    [
        ("planner", "planner"),
        ("persona_generator", "personas"),
        ("interviewer", "analyst"),
        ("analyst", "analyst"),
        ("requirement_engineer", "engineer"),
        ("backlog_manager", "backlog"),
    ],
)
async def test_the_step_a_message_goes_to_answers_it(
    client: AsyncClient, model: _Model, target: str, step: str
) -> None:
    thread_id = await _project(client)
    model.target = target
    model.instruction = "Keep the product free."
    model.answers[step] = {"action": "already_met", "frame": True, "note": "It is free."}
    before = {name: len(found) for name, found in model.directives.items()}

    await _ask(client, thread_id)

    asked = {
        name
        for name, found in model.directives.items()
        if any(_listed(directive) for directive in found[before.get(name, 0) :])
    }
    assert asked == {step}
    said = await _said(client, thread_id)
    assert 'Already met: "Keep the product free.". It is free.' in said
    assert "Not confirmed as done" not in said


async def test_what_the_user_writes_while_approving_the_specification_is_for_the_backlog(
    client: AsyncClient, model: _Model
) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_spec"]))["run"]
    review = await _pending(client, run["id"])
    model.answers["backlog"] = {"action": "already_met", "frame": True, "note": "Done."}

    answered = await _resume(
        client, run["id"], review, option="ok", feedback="Keep the stories small."
    )

    assert answered.status_code == 202, answered.text
    assert any("] Keep the stories small." in found for found in model.directives["backlog"])
    assert 'Already met: "Keep the stories small.". Done.' in await _said(client, thread_id)


async def test_the_engineer_passes_a_request_about_the_backlog_on_to_it(
    client: AsyncClient, model: _Model
) -> None:
    thread_id = await _project(client)
    model.target = "requirement_engineer"
    model.instruction = "Order the stories by value."
    model.answers["engineer"] = {"action": "for_backlog", "note": "It is about the order."}
    model.answers["backlog"] = {"action": "already_met", "frame": True, "note": "Ordered."}

    await _ask(client, thread_id)

    assert any("] Order the stories by value." in found for found in model.directives["backlog"])
    said = await _said(client, thread_id)
    assert 'Passed to the backlog: "Order the stories by value.". It is about the order.' in said
    assert 'Already met: "Order the stories by value.". Ordered.' in said
    assert "Not confirmed as done" not in said


async def test_a_plan_made_again_rewrites_the_documents_of_the_first_research(
    client: AsyncClient, model: _Model
) -> None:
    thread_id = await _project(client)
    model.target = "planner"
    model.instruction = "Also interview support staff."

    run_id = await _ask(client, thread_id)

    run = (await client.get(f"{API}/runs/{run_id}")).json()
    listed = await client.get(
        f"{API}/projects/{run['project_id']}/artifacts", params={"limit": 200}
    )
    kinds = [entry["kind"] for entry in listed.json()["items"]]
    assert kinds.count("elicitation_plan") == 1
    assert kinds.count("research_corpus") == 1
    corpus = next(e for e in listed.json()["items"] if e["kind"] == "research_corpus")
    items = (
        await client.get(f"{API}/artifacts/{corpus['id']}/items", params={"limit": 200})
    ).json()["items"]
    statuses = {item["review_status"] for item in items if item["kind"] == "source_document"}
    assert "superseded" in statuses
    assert statuses != {"superseded"}


async def test_a_request_its_step_leaves_unanswered_is_listed_and_not_given_to_another(
    client: AsyncClient, model: _Model
) -> None:
    thread_id = await _project(client)
    model.target = "analyst"
    model.instruction = "Keep the product free."
    before = {name: len(found) for name, found in model.directives.items()}

    await _ask(client, thread_id)

    asked = {
        name
        for name, found in model.directives.items()
        if any(_listed(directive) for directive in found[before.get(name, 0) :])
    }
    assert asked == {"analyst"}
    said = await _said(client, thread_id)
    assert 'Not answered: "Keep the product free.".' in said
    assert "Not confirmed as done:\n- Keep the product free." in said


async def test_what_the_router_wrote_takes_nothing_out(client: AsyncClient, model: _Model) -> None:
    thread_id = await _project(client)
    model.withdraw = _EXTRA  # quoted from the instruction of the router, which the user never typed

    run_id = await _ask(client, thread_id, "Tidy up the backlog.")

    assert "superseded" not in (await _stories(client, run_id))[_EXTRA]
    assert "it quotes no words of the user" in await _notes(client, run_id)
    assert any("- Tidy up the backlog." in found for found in model.directives["backlog"])


async def test_the_router_reads_only_what_stands(client: AsyncClient, model: _Model) -> None:
    thread_id = await _project(client)
    model.withdraw = _EXTRA
    await _ask(client, thread_id, _ASKS)
    model.withdraw = ""
    model.listed_backlog.clear()

    await _ask(client, thread_id)

    assert "Search mentors by skill" in model.listed_backlog[0]
    assert _EXTRA not in model.listed_backlog[0]


async def test_what_the_user_decided_holds_in_the_runs_that_follow(
    client: AsyncClient, model: _Model
) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_spec"]))["run"]
    review = await _pending(client, run["id"])
    await _resume(client, run["id"], review, option="ok", feedback="The product stays free.")
    while (await client.get(f"{API}/runs/{run['id']}")).json()["status"] == "interrupted":
        review = await _pending(client, run["id"])
        # The questions about what the last check left open have no option: leave them empty.
        body = {"option": "ok"} if review["options"] else {}
        assert (await _resume(client, run["id"], review, **body)).status_code == 202
    model.directives.clear()
    model.decisions.clear()

    await _ask(client, thread_id, "Order the stories by value.")
    model.target = "requirement_engineer"
    await _ask(client, thread_id, "Shorten the purpose.")

    heading = "What the user decided or asked in earlier runs of this project"
    second, third = model.directives["backlog"][0], model.directives["engineer"][-1]
    assert heading in second
    assert "- The product stays free." in second
    assert "- The product stays free." in third
    assert "- Order the stories by value." in third
    assert "- The product stays free." in model.decisions[-1]


async def test_a_step_is_not_told_to_do_the_work_of_another(
    client: AsyncClient, model: _Model
) -> None:
    for_analysis = "Change the analyzed requirements."
    model.target, model.instruction = "analyst", for_analysis
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_analysis"]))["run"]
    for option, feedback in (
        ("other", "Make it quiet."),
        ("reject_reinterview", "Ask them again."),
        ("accept", None),
    ):
        review = await _pending_review(client, run["id"])
        answered = await _resume(client, run["id"], review, option=option, feedback=feedback)
        assert answered.status_code == 202, answered.text

    assert any(for_analysis in found for found in model.directives["analyst"])
    for step in ("engineer", "backlog"):
        assert model.directives[step]
        for found in model.directives[step]:
            assert for_analysis not in found, step
            assert "Interview the stakeholders again" not in found, step
