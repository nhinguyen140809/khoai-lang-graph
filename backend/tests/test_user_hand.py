"""What the user wrote, edited or deleted stands when an agent writes the document again."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest

import khoailanggraph.llm.factory as llm_factory
from support.fake_data import DemoData
from test_api_executor import API, _pending_review, _resume, _send, _thread, app, client

if TYPE_CHECKING:
    from collections.abc import Iterator

    from httpx import AsyncClient

__all__ = ["app", "client"]

_MINE = "The platform shall do exactly what I wrote."


def _block(prompt: str, tag: str) -> str:
    found = re.findall(rf"<{tag}>\n(.*?)\n?</{tag}>", prompt, flags=re.DOTALL)
    return str(found[-1]) if found else ""


def _applied(directive: str, items: list[str]) -> list[dict[str, Any]]:
    """An answer that says each listed request was applied to `items`."""
    listed = re.findall(r"^\[([A-Z]-[\d-]+)\]", directive, flags=re.MULTILINE)
    return [
        {"request": key, "action": "applied", "items": items, "note": "Done."} for key in listed
    ]


class _Rewriting(DemoData):
    """The scripted model, whose engineer writes every requirement of its first answer again on
    every pass, and whose analyst does the same with the analysis."""

    def __init__(self) -> None:
        super().__init__()
        self.directives: list[str] = []
        self.backlog_reads: list[str] = []
        self.decisions: list[str] = []
        self.claim: list[str] = []
        self.analysis_rewrites = ""
        self.analyst_reads: list[str] = []
        self.route_to = ""

    def IntentDirectiveOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        routed = dict(DemoData.IntentDirectiveOutput(system, user, call_number))
        if self.route_to:
            routed["target_node"] = self.route_to
        return routed

    def AnalystOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        draft = dict(DemoData.AnalystOutput(system, user, call_number))
        self.analyst_reads.append(_block(user, "directive"))
        if self.claim:
            draft["requests"] = _applied(_block(user, "directive"), self.claim)
        if self.analysis_rewrites:
            first = {**draft["analyzed_requirements"][0], "ref": self.analysis_rewrites}
            draft["analyzed_requirements"] = [first, *draft["analyzed_requirements"][1:]]
        return draft

    def EngineerOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        directive = _block(user, "directive")
        self.directives.append(directive)
        draft = dict(DemoData.EngineerOutput(system, user, 1))
        if self.claim:
            draft["requests"] = _applied(directive, self.claim)
        return draft

    def BacklogOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.backlog_reads.append(_block(user, "specification"))
        return dict(DemoData.BacklogOutput(system, user, call_number))

    def ValidatorOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.decisions.append(_block(user, "decisions"))
        return dict(DemoData.ValidatorOutput(system, user, call_number))


@pytest.fixture
def model() -> Iterator[_Rewriting]:
    data = _Rewriting()
    llm_factory.reset_model_cache()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        yield data
    llm_factory.reset_model_cache()


async def _items(client: AsyncClient, artifact_id: str) -> dict[str, dict[str, Any]]:
    listed = await client.get(f"{API}/artifacts/{artifact_id}/items", params={"limit": 200})
    return {item["key"]: item for item in listed.json()["items"]}


async def _review(client: AsyncClient, node: str = "checkpoint_spec") -> tuple[str, dict[str, Any]]:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, [node]))["run"]
    return run["id"], await _pending_review(client, run["id"])


async def _edit(client: AsyncClient, item: dict[str, Any], **content: Any) -> None:
    edited = await client.patch(
        f"{API}/items/{item['id']}", json={"content": {**item["content"], **content}}
    )
    assert edited.status_code == 200, edited.text


async def _rework(client: AsyncClient, run_id: str, review: dict[str, Any]) -> None:
    answered = await _resume(
        client, run_id, review, option="not_ok", feedback="Shorten the purpose."
    )
    assert answered.status_code == 202, answered.text


async def _notes(client: AsyncClient, run_id: str) -> list[str]:
    steps = (await client.get(f"{API}/runs/{run_id}/steps", params={"limit": 200})).json()
    return [note["text"] for step in steps["items"] for note in step.get("notes", [])]


async def test_a_requirement_the_user_edited_is_not_written_over(
    client: AsyncClient, model: _Rewriting
) -> None:
    run_id, review = await _review(client)
    spec = review["review_artifacts"][0]["artifact_id"]
    await _edit(client, (await _items(client, spec))["REQ-001"], statement=_MINE)

    await _rework(client, run_id, review)

    assert (await _items(client, spec))["REQ-001"]["content"]["statement"] == _MINE
    assert "REQ-001 Search mentors" in model.directives[-1]
    assert any("stays as you wrote it" in note for note in await _notes(client, run_id))


async def test_a_request_of_the_user_may_change_what_they_edited(
    client: AsyncClient, model: _Rewriting
) -> None:
    run_id, review = await _review(client)
    spec = review["review_artifacts"][0]["artifact_id"]
    await _edit(client, (await _items(client, spec))["REQ-001"], statement=_MINE)
    model.claim = ["REQ-001"]

    await _rework(client, run_id, review)

    assert (await _items(client, spec))["REQ-001"]["content"]["statement"] != _MINE
    notes = await _notes(client, run_id)
    assert any("changed for a request of yours" in note for note in notes), notes


async def test_a_requirement_the_user_deleted_is_not_written_again(
    client: AsyncClient, model: _Rewriting
) -> None:
    run_id, review = await _review(client)
    spec = review["review_artifacts"][0]["artifact_id"]
    gone = (await _items(client, spec))["REQ-002"]
    assert (await client.delete(f"{API}/items/{gone['id']}")).status_code == 204

    await _rework(client, run_id, review)

    titles = [item["content"]["title"] for item in (await _items(client, spec)).values()]
    assert gone["content"]["title"] not in titles
    assert gone["content"]["title"] in model.directives[-1]
    assert any("You deleted" in note for note in await _notes(client, run_id)), (
        await _notes(client, run_id),
        (await client.get(f"{API}/runs/{run_id}/steps")).json()["items"][-4:],
    )


async def test_a_requirement_the_user_added_has_the_user_as_its_source(
    client: AsyncClient, model: _Rewriting
) -> None:
    run_id, review = await _review(client)
    spec = review["review_artifacts"][0]["artifact_id"]
    like = (await _items(client, spec))["REQ-001"]["content"]
    added = await client.post(
        f"{API}/artifacts/{spec}/items",
        json={
            "kind": "spec_requirement",
            "content": {**like, "title": "Added by me", "statement": _MINE},
        },
    )
    assert added.status_code == 201, added.text
    key = added.json()["key"]

    answered = await _resume(client, run_id, review, option="ok")

    assert answered.status_code == 202
    assert f"- The user wrote or edited the requirement {key} themselves." in model.decisions[-1]
    run = (await client.get(f"{API}/runs/{run_id}")).json()
    listed = await client.get(f"{API}/projects/{run['project_id']}/items", params={"limit": 200})
    titles = [
        item["content"].get("title", "")
        for item in listed.json()["items"]
        if item["kind"] == "validation_issue"
    ]
    assert not any(f"{key} comes from no analysis item" == title for title in titles), titles


async def _leave_open_points(client: AsyncClient, run_id: str) -> None:
    """Answer nothing at the questions about what the last check left open, which ends the run."""
    if (await client.get(f"{API}/runs/{run_id}")).json()["status"] == "interrupted":
        waiting = await client.get(f"{API}/runs/{run_id}/interrupts", params={"status": "pending"})
        left = waiting.json()["items"][0]
        assert left["node"] == "ask_open_issues"
        assert (await _resume(client, run_id, left)).status_code == 202


async def test_an_approval_alone_does_not_make_an_item_the_users(
    client: AsyncClient, model: _Rewriting
) -> None:
    run_id, review = await _review(client)
    await _resume(client, run_id, review, option="ok")
    await _leave_open_points(client, run_id)
    thread_id = (await client.get(f"{API}/runs/{run_id}")).json()["thread_id"]
    passes = len(model.directives)

    later = await client.post(
        f"{API}/threads/{thread_id}/messages", json={"content": "Also work offline."}
    )

    assert later.status_code == 201, later.text
    assert len(model.directives) > passes, "the specification is written again"
    assert "The user wrote or edited these" not in model.directives[-1]


async def test_the_analysis_the_user_edited_stays_when_it_is_made_again(
    client: AsyncClient, model: _Rewriting
) -> None:
    run_id, review = await _review(client, "checkpoint_analysis")
    analysis = review["review_artifacts"][0]["artifact_id"]
    items = await _items(client, analysis)
    target = next(item for item in items.values() if item["kind"] == "analyzed_requirement")
    await _edit(client, target, statement=_MINE)
    model.analysis_rewrites = target["key"]

    answered = await _resume(
        client, run_id, review, option="reject_reanalyse", feedback="Look at privacy again."
    )

    assert answered.status_code == 202, answered.text
    assert (await _items(client, analysis))[target["key"]]["content"]["statement"] == _MINE
    assert f"- {target['key']} " in model.analyst_reads[-1]


async def test_a_request_that_names_an_analysis_item_of_the_user_may_change_it(
    client: AsyncClient, model: _Rewriting
) -> None:
    run_id, review = await _review(client, "checkpoint_analysis")
    analysis = review["review_artifacts"][0]["artifact_id"]
    items = await _items(client, analysis)
    target = next(item for item in items.values() if item["kind"] == "analyzed_requirement")
    await _edit(client, target, statement=_MINE)
    model.analysis_rewrites = target["key"]
    model.claim = [target["key"]]

    await _resume(
        client,
        run_id,
        review,
        option="reject_reanalyse",
        feedback=f"Write {target['key']} again from the interviews.",
    )

    now = (await _items(client, analysis))[target["key"]]
    assert now["content"]["statement"] != _MINE
    assert any("changed for a request of yours" in note for note in await _notes(client, run_id))


async def test_the_backlog_manager_reads_the_standing_requirements_only(
    client: AsyncClient, model: _Rewriting
) -> None:
    run_id, review = await _review(client)
    spec = review["review_artifacts"][0]["artifact_id"]
    gone = (await _items(client, spec))["REQ-002"]
    marked = await client.patch(f"{API}/items/{gone['id']}", json={"review_status": "superseded"})
    assert marked.status_code == 200, marked.text

    await _resume(client, run_id, review, option="ok")

    assert '"REQ-001"' in model.backlog_reads[0]
    assert '"key": "REQ-002"' not in model.backlog_reads[0]


async def _personas(client: AsyncClient, artifact_id: str) -> list[dict[str, Any]]:
    items = (await _items(client, artifact_id)).values()
    return [
        item
        for item in items
        if item["kind"] == "persona" and item["review_status"] != "superseded"
    ]


async def _interviewed(client: AsyncClient, run_id: str) -> str:
    run = (await client.get(f"{API}/runs/{run_id}")).json()
    assert run["status"] != "failed", run["error"]
    listed = await client.get(f"{API}/projects/{run['project_id']}/items", params={"limit": 200})
    return " ".join(
        str(item["content"].get("speaker"))
        for item in listed.json()["items"]
        if item["kind"] == "interview_message"
    )


async def test_the_interviews_follow_the_interviewees_as_the_user_left_them(
    client: AsyncClient, model: _Rewriting
) -> None:
    thread_id = await _thread(client)
    sent = await _send(client, thread_id, ["checkpoint_personas", "checkpoint_spec"])
    run_id = sent["run"]["id"]
    review = await _pending_review(client, run_id)
    catalog = review["review_artifacts"][0]["artifact_id"]
    first, second, *_ = await _personas(client, catalog)
    assert (await client.delete(f"{API}/items/{first['id']}")).status_code == 204
    added = await client.post(
        f"{API}/artifacts/{catalog}/items",
        json={"kind": "persona", "content": {**second["content"], "name": "My interviewee"}},
    )
    assert added.status_code == 201, added.text

    answered = await _resume(client, run_id, review, option="approve")

    assert answered.status_code == 202, answered.text
    speakers = await _interviewed(client, run_id)
    assert first["key"] not in speakers
    assert added.json()["key"] in speakers


async def test_the_personas_of_the_user_stay_when_the_interviewees_are_made_again(
    client: AsyncClient, model: _Rewriting
) -> None:
    run_id, review = await _review(client, "checkpoint_personas")
    catalog = review["review_artifacts"][0]["artifact_id"]
    first, second, *_ = await _personas(client, catalog)
    await _edit(client, first, background="The background I gave them.")
    assert (await client.delete(f"{API}/items/{second['id']}")).status_code == 204

    model.route_to = "persona_generator"

    answered = await _resume(
        client, run_id, review, option="other", feedback="Make the interviewees again."
    )

    assert answered.status_code == 202, answered.text
    names = {item["content"]["name"]: item for item in await _personas(client, catalog)}
    assert names[first["content"]["name"]]["key"] == first["key"]
    assert names[first["content"]["name"]]["content"]["background"] == "The background I gave them."
    assert second["content"]["name"] not in names
    assert len(names) == len(set(names))
    assert any("You deleted" in note for note in await _notes(client, run_id))


async def test_a_run_with_no_interviewee_left_says_why_it_stops(
    client: AsyncClient, model: _Rewriting
) -> None:
    run_id, review = await _review(client, "checkpoint_personas")
    for persona in await _personas(client, review["review_artifacts"][0]["artifact_id"]):
        assert (await client.delete(f"{API}/items/{persona['id']}")).status_code == 204

    await _resume(client, run_id, review, option="approve")

    run = (await client.get(f"{API}/runs/{run_id}")).json()
    assert run["status"] == "failed"
    assert "no interviewee is left" in run["error"]["message"]
