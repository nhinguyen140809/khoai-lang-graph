"""A request about the interviewees goes to the step it needs and changes only what it names, proven
over HTTP: the plan, the documents, or the personas alone."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from pydantic import ValidationError

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering.persona_outputs import generator_output_for
from support.api_runs import (
    API,
    app,
    client,
    open_thread,
    pending_interrupt,
    resume_run,
    send_task,
)
from support.fake_data import DemoData

if TYPE_CHECKING:
    from collections.abc import Iterator

    from httpx import AsyncClient

__all__ = ["app", "client"]

CURRENT = ["PER-001", "PER-002", "PER-003"]
REQUEST = "Make the student a part-time student."


class _Revising(DemoData):
    """The scripted model, which sends every later message to the step that a test sets and returns
    the revision that it sets."""

    def __init__(self) -> None:
        super().__init__()
        self.target = "persona_generator"
        self.replaces: list[str] = []
        self.removes: list[str] = []
        self.prompts: list[str] = []
        self.documents_read = 0
        self.routing_prompts: list[str] = []

    def IntentDirectiveOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.routing_prompts.append(user)
        routed = dict(DemoData.IntentDirectiveOutput(system, user, call_number))
        return {**routed, "target_node": self.target, "instruction": REQUEST}

    def MinerOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.documents_read += 1
        return dict(DemoData.MinerOutput(system, user, call_number))

    def PersonaRevisionOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.prompts.append(user)
        whole = dict(DemoData.GeneratorOutputV2(system, user, call_number))
        student = {**whole["personas"][0], "name": "Minh, part-time student"}
        written = [{**student, "supersedes": self.replaces}] if self.replaces else []
        return {**whole, "personas": written, "removes": self.removes}


@pytest.fixture
def model() -> Iterator[_Revising]:
    data = _Revising()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        yield data


async def _personas(client: AsyncClient, thread_id: str) -> dict[str, dict[str, Any]]:
    thread = (await client.get(f"{API}/threads/{thread_id}")).json()
    listed = await client.get(f"{API}/projects/{thread['project_id']}/artifacts")
    catalog = next(row for row in listed.json()["items"] if row["kind"] == "persona_catalog")
    items = await client.get(f"{API}/artifacts/{catalog['id']}/items")
    return {row["key"]: row for row in items.json()["items"] if row["kind"] == "persona"}


async def _walked(client: AsyncClient, run_id: str) -> list[str]:
    steps = await client.get(f"{API}/runs/{run_id}/steps", params={"limit": 100})
    return [step["node"] for step in steps.json()["items"]]


async def test_a_later_request_replaces_one_persona_and_interviews_only_the_new_one(
    client: AsyncClient, model: _Revising
) -> None:
    thread_id = await open_thread(client)
    first = (await send_task(client, thread_id, []))["run"]
    before = await _personas(client, thread_id)
    asked_before = (await _walked(client, first["id"])).count("persona_agent")
    model.replaces = ["PER-001"]

    second = (await send_task(client, thread_id, [], content=REQUEST))["run"]

    assert second["status"] == "succeeded", second
    after = await _personas(client, thread_id)
    assert after["PER-001"]["review_status"] == "superseded"
    assert after["PER-004"]["content"]["name"] == "Minh, part-time student"
    assert after["PER-004"]["content"]["interview_status"] == "completed"
    for key in ("PER-002", "PER-003"):
        assert after[key]["version"] == before[key]["version"], "nobody asked to change it"
    walked = await _walked(client, second["id"])
    assert walked[:4] == [
        "intent_router",
        "persona_generator",
        "checkpoint_personas",
        "interviewer",
    ]
    assert not {"planner", "corpus_builder", "stakeholder_miner"} & set(walked)
    assert walked.count("persona_agent") == asked_before / len(CURRENT)


async def test_the_persona_generator_reads_the_current_personas_and_the_request(
    client: AsyncClient, model: _Revising
) -> None:
    thread_id = await open_thread(client)
    await send_task(client, thread_id, [])
    await send_task(client, thread_id, [], content=REQUEST)

    (prompt,) = model.prompts
    given = prompt.split("<current_personas>")[1].split("</current_personas>")[0]
    assert all(f'"key": "{key}"' in given for key in CURRENT)
    assert REQUEST in prompt.split("<decisions>")[1]


async def test_leaving_a_persona_out_goes_on_to_the_analysis_without_another_interview(
    client: AsyncClient, model: _Revising
) -> None:
    thread_id = await open_thread(client)
    await send_task(client, thread_id, [])
    model.removes = ["PER-003"]

    run = (await send_task(client, thread_id, [], content="Leave the administrator out."))["run"]

    walked = await _walked(client, run["id"])
    assert walked[:4] == ["intent_router", "persona_generator", "checkpoint_personas", "analyst"]
    assert (await _personas(client, thread_id))["PER-003"]["review_status"] == "superseded"


async def test_a_persona_that_was_replaced_is_not_interviewed_in_a_later_run(
    client: AsyncClient, model: _Revising
) -> None:
    thread_id = await open_thread(client)
    await send_task(client, thread_id, [])
    model.replaces = ["PER-001"]
    await send_task(client, thread_id, [], content=REQUEST)
    model.replaces = []

    await send_task(client, thread_id, [], content="Nothing else about them.")

    given = model.prompts[-1].split("<current_personas>")[1].split("</current_personas>")[0]
    assert '"key": "PER-001"' not in given
    assert '"key": "PER-004"' in given


async def test_another_answer_at_the_review_of_the_personas_changes_only_what_it_says(
    client: AsyncClient, model: _Revising
) -> None:
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_personas"]))["run"]
    review = await pending_interrupt(client, run["id"])
    model.replaces = ["PER-001"]

    answered = await resume_run(client, run["id"], review, option="other", feedback=REQUEST)

    assert answered.status_code == 202, answered.text
    assert (await pending_interrupt(client, run["id"]))["node"] == "checkpoint_personas"
    walked = await _walked(client, run["id"])
    assert walked.count("corpus_builder") == 1, "the documents are not searched again"
    personas = await _personas(client, thread_id)
    live = {key for key, row in personas.items() if row["review_status"] != "superseded"}
    assert live == {"PER-002", "PER-003", "PER-004"}


async def _edit_at_the_review(client: AsyncClient, thread_id: str) -> None:
    """Delete the last persona and add one by hand, while the review of the personas waits."""
    personas = await _personas(client, thread_id)
    gone = await client.delete(f"{API}/items/{personas['PER-003']['id']}")
    assert gone.status_code == 204, gone.text
    first = personas["PER-001"]
    content = {
        **first["content"],
        "name": "Lan, evening student",
        "interview_status": "not_started",
    }
    added = await client.post(
        f"{API}/artifacts/{first['artifact_id']}/items",
        json={"kind": "persona", "content": content},
    )
    assert added.status_code == 201, added.text


async def test_the_interviews_after_the_review_hear_the_personas_that_exist_then(
    client: AsyncClient, model: _Revising
) -> None:
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_personas"]))["run"]
    review = await pending_interrupt(client, run["id"])
    await _edit_at_the_review(client, thread_id)

    answered = await resume_run(client, run["id"], review, option="approve")

    assert answered.status_code == 202, answered.text
    assert answered.json()["status"] == "succeeded", answered.json()
    personas = await _personas(client, thread_id)
    assert "PER-003" not in personas
    heard = {
        key for key, row in personas.items() if row["content"]["interview_status"] == "completed"
    }
    assert heard == {"PER-001", "PER-002", "PER-004"}


async def test_a_retry_after_the_review_reads_the_personas_that_exist(
    client: AsyncClient, model: _Revising
) -> None:
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_personas"]))["run"]
    review = await pending_interrupt(client, run["id"])
    await _edit_at_the_review(client, thread_id)
    await resume_run(client, run["id"], review, option="approve")
    steps = (await client.get(f"{API}/runs/{run['id']}/steps", params={"limit": 200})).json()
    interviewer = next(step for step in steps["items"] if step["node"] == "interviewer")

    retried = await client.post(
        f"{API}/runs/{run['id']}/retry", json={"from_step_id": interviewer["id"]}
    )

    assert retried.json()["status"] == "succeeded", retried.json()
    retried_steps = await client.get(
        f"{API}/runs/{retried.json()['id']}/steps", params={"limit": 200}
    )
    asked = [step for step in retried_steps.json()["items"] if step["node"] == "persona_agent"]
    assert asked, "the retry interviews again"


async def _corpus(client: AsyncClient, thread_id: str) -> dict[str, Any]:
    thread = (await client.get(f"{API}/threads/{thread_id}")).json()
    listed = await client.get(f"{API}/projects/{thread['project_id']}/artifacts")
    (corpus,) = [row for row in listed.json()["items"] if row["kind"] == "research_corpus"]
    items = (await client.get(f"{API}/artifacts/{corpus['id']}/items")).json()["items"]
    kinds = [row["kind"] for row in items]
    return {kind: kinds.count(kind) for kind in ("source_document", "stakeholder_observation")}


RESEARCH = ["corpus_builder", "stakeholder_miner", "persona_generator", "checkpoint_personas"]


@pytest.mark.parametrize(
    ("target", "way"),
    [
        ("planner", ["planner", *RESEARCH]),
        ("corpus_builder", RESEARCH),
        ("persona_generator", RESEARCH[2:]),
    ],
)
async def test_a_later_request_may_begin_again_at_the_plan_the_documents_or_the_personas(
    client: AsyncClient, model: _Revising, target: str, way: list[str]
) -> None:
    """The plan and the corpus were created again, which a project with one of each refuses."""
    thread_id = await open_thread(client)
    await send_task(client, thread_id, [])
    corpus, read = await _corpus(client, thread_id), model.documents_read
    model.target = target

    run = (await send_task(client, thread_id, [], content=REQUEST))["run"]

    assert run["status"] == "succeeded", run["error"]
    walked = await _walked(client, run["id"])
    assert walked[: len(way) + 2] == ["intent_router", *way, "analyst"]
    assert await _corpus(client, thread_id) == corpus, "the search found nothing new"
    assert model.documents_read == read, "a document is read once"


async def test_a_document_added_later_is_the_only_one_read_and_its_findings_join_the_others(
    client: AsyncClient, model: _Revising
) -> None:
    thread_id = await open_thread(client)
    await send_task(client, thread_id, [])
    before, read = await _corpus(client, thread_id), model.documents_read
    project_id = (await client.get(f"{API}/threads/{thread_id}")).json()["project_id"]
    uploaded = await client.post(
        f"{API}/projects/{project_id}/documents",
        files={
            "file": ("staff.txt", b"Parking staff repeat the same answers daily.", "text/plain")
        },
    )
    assert uploaded.status_code == 201, uploaded.text
    model.target = "corpus_builder"

    run = (await send_task(client, thread_id, [], content="Read the notes I added."))["run"]

    assert "- uploaded documents not read yet: staff" in model.routing_prompts[-1]
    assert "  - PER-001 " in model.routing_prompts[-1]
    assert run["status"] == "succeeded", run["error"]
    assert model.documents_read == read + 1
    after = await _corpus(client, thread_id)
    assert {kind: after[kind] - before[kind] for kind in after} == {
        "source_document": 1,
        "stakeholder_observation": 1,
    }
    given = model.prompts[-1].split("<observations>")[1].split("</observations>")[0]
    assert "Parking staff repeat the same answers daily." in given
    assert '"key": "OBS-001"' in given


def _revision(**changes: Any) -> dict[str, Any]:
    frame = {
        "notes": [{"kind": "doing", "text": "I am revising the interviewees."}],
        "report": "A report.",
        "selection_rationale": "why",
        "stakeholder_groups": [],
        "uncovered_stakeholder_types": [],
        "personas": [],
        "removes": [],
    }
    return {**frame, **changes}


def test_a_revision_names_only_personas_that_exist_and_leaves_somebody_to_interview() -> None:
    schema = generator_output_for(["OBS-001"], ["speed"], CURRENT)

    assert schema.__name__ == "PersonaRevisionOutput"
    schema.model_validate(_revision(removes=["PER-002"]))
    with pytest.raises(ValidationError, match="PER-009"):
        schema.model_validate(_revision(removes=["PER-009"]))
    with pytest.raises(ValidationError, match="keep at least one persona"):
        schema.model_validate(_revision(removes=CURRENT))


def test_a_first_set_has_no_field_of_a_revision() -> None:
    schema = str(generator_output_for(["OBS-001"], ["speed"]).model_json_schema())

    assert "supersedes" not in schema
    assert "removes" not in schema
