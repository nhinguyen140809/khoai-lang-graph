"""A requirement can be taken out of the specification, on a ground the code can check."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any
from unittest.mock import patch
from uuid import UUID

import pytest
from sqlalchemy import select

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering import review, withdrawal
from khoailanggraph.agents.requirements_engineering.outputs import WithdrawalDraft
from khoailanggraph.features.artifacts.models import TraceLinkRow
from support.fake_data import DemoData
from test_api_executor import API, _pending, _resume, _send, _thread, app, client

if TYPE_CHECKING:
    from collections.abc import Iterator

    from fastapi import FastAPI
    from httpx import AsyncClient

__all__ = ["app", "client"]

_ASKS = "Take out the booking requirement."


def _block(prompt: str, tag: str) -> str:
    found = re.findall(rf"<{tag}>\n(.*?)\n?</{tag}>", prompt, flags=re.DOTALL)
    return str(found[-1]) if found else ""


class _Withdrawing(DemoData):
    """The scripted model, whose engineer takes out what a test tells it to, on the pass that the
    test names."""

    def __init__(self) -> None:
        super().__init__()
        self.passes = 0
        self.on_pass = 0
        self.withdrawn: list[dict[str, Any]] = []
        self.directives: list[str] = []
        self.replaced: list[str] = []

    def EngineerOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.passes += 1
        self.directives.append(_block(user, "directive"))
        draft = dict(DemoData.EngineerOutput(system, user, min(self.passes, 2)))
        if self.passes >= self.on_pass > 0:
            draft["requirements"] = []
        if self.passes >= self.on_pass > 0:  # the model may name it again on a later pass
            draft["withdrawn"] = self.withdrawn
        return draft

    def ValidatorOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        self.replaced.append(_block(user, "replaced"))
        return dict(DemoData.ValidatorOutput(system, user, call_number))


@pytest.fixture
def model() -> Iterator[_Withdrawing]:
    data = _Withdrawing()
    llm_factory.reset_model_cache()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        yield data
    llm_factory.reset_model_cache()


async def _document(client: AsyncClient, run_id: str, kind: str) -> dict[str, Any]:
    project = (await client.get(f"{API}/runs/{run_id}")).json()["project_id"]
    listed = await client.get(f"{API}/projects/{project}/artifacts", params={"kind": kind})
    found = listed.json()["items"][0]
    items = await client.get(f"{API}/artifacts/{found['id']}/items", params={"limit": 200})
    content = (await client.get(f"{API}/artifacts/{found['id']}")).json()["content"]
    return {"content": content, "items": {item["key"]: item for item in items.json()["items"]}}


async def _until_the_review(client: AsyncClient) -> tuple[str, dict[str, Any]]:
    """A run at its first review of the specification, after the repair its check sent back."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_spec"]))["run"]
    return run["id"], await _pending(client, run["id"])


async def _until_a_review_with_a_backlog(client: AsyncClient) -> tuple[str, dict[str, Any]]:
    """A later run of a finished thread at its review of the specification: the backlog exists."""
    run_id, first = await _until_the_review(client)
    assert (await _resume(client, run_id, first, option="ok")).status_code == 202
    thread_id = (await client.get(f"{API}/runs/{run_id}")).json()["thread_id"]
    later = await client.post(
        f"{API}/threads/{thread_id}/messages",
        json={
            "content": "Look at it again.",
            "run_config": {"review_checkpoints": ["checkpoint_spec"]},
        },
    )
    assert later.status_code == 201, later.text
    later_id = str(later.json()["message"]["run_id"])
    return later_id, await _pending(client, later_id)


async def test_a_requirement_the_user_takes_out_leaves_the_documents_with_a_reason(
    client: AsyncClient, model: _Withdrawing
) -> None:
    model.on_pass = 4
    model.withdrawn = [
        {"requirement": "REQ-002", "reason": "The user does not want it.", "asked_by_user": _ASKS}
    ]
    run_id, interrupt = await _until_a_review_with_a_backlog(client)

    answered = await _resume(client, run_id, interrupt, option="not_ok", feedback=_ASKS)

    assert answered.status_code == 202, answered.text
    spec = await _document(client, run_id, "requirement_specification")
    gone = spec["items"]["REQ-002"]
    assert gone["review_status"] == "superseded"
    line = f"{gone['content']['title']}: The user does not want it."
    assert line in spec["content"]["out_of_scope"]
    after = await _document(client, run_id, "product_backlog")
    statuses = {key: item["review_status"] for key, item in after["items"].items()}
    # US-002 implements only the requirement that went; the other stories stay.
    assert statuses["US-002"] == "superseded"
    assert "superseded" not in {statuses[key] for key in ("US-001", "US-003", "US-004")}
    steps = (await client.get(f"{API}/runs/{run_id}/steps", params={"limit": 200})).json()["items"]
    notes = [note["text"] for step in steps for note in step.get("notes", [])]
    assert "Book a session: taken out. The user does not want it." in notes
    assert "Taken out of the backlog with them: Book a mentor session." in notes

    # The validator reads why nothing stands in its place.
    review_again = await _pending(client, run_id)
    assert (await _resume(client, run_id, review_again, option="ok")).status_code == 202
    assert line in model.replaced[-1]
    assert "withdrawn_by_the_user" in model.replaced[-1]

    # A later run of the thread is told, and keeps the line although its engineer writes the frame
    # again without it.
    thread_id = (await client.get(f"{API}/runs/{run_id}")).json()["thread_id"]
    later = await client.post(
        f"{API}/threads/{thread_id}/messages", json={"content": "Also work offline."}
    )
    assert later.status_code == 201, later.text
    assert model.passes == 5
    assert line in model.directives[-1]
    later_id = later.json()["message"]["run_id"]
    steps = (await client.get(f"{API}/runs/{later_id}/steps", params={"limit": 200})).json()
    notes = [note["text"] for step in steps["items"] for note in step.get("notes", [])]
    assert not any("was not taken out" in text for text in notes), notes
    spec = await _document(client, run_id, "requirement_specification")
    assert line in spec["content"]["out_of_scope"]


async def test_a_withdrawal_that_quotes_nothing_the_user_said_is_refused_and_said(
    client: AsyncClient, model: _Withdrawing
) -> None:
    model.on_pass = 4
    model.withdrawn = [
        {"requirement": "REQ-002", "reason": "Not needed.", "asked_by_user": "Drop the booking"}
    ]
    run_id, interrupt = await _until_a_review_with_a_backlog(client)

    await _resume(client, run_id, interrupt, option="not_ok", feedback="Shorten the purpose.")

    spec = await _document(client, run_id, "requirement_specification")
    assert spec["items"]["REQ-002"]["review_status"] != "superseded"
    steps = (await client.get(f"{API}/runs/{run_id}/steps", params={"limit": 200})).json()["items"]
    notes = [note["text"] for step in steps for note in step.get("notes", [])]
    assert any("was not taken out" in text for text in notes), notes


async def test_a_rework_merges_a_flagged_requirement_into_the_one_that_says_it(
    client: AsyncClient, app: FastAPI, model: _Withdrawing
) -> None:
    model.on_pass = 2
    model.withdrawn = [
        {"requirement": "REQ-004", "reason": "It says the same.", "covered_by": "REQ-001"}
    ]

    run_id, _interrupt = await _until_the_review(client)

    spec = await _document(client, run_id, "requirement_specification")
    assert spec["items"]["REQ-004"]["review_status"] == "superseded"
    assert not any("It says the same." in line for line in spec["content"]["out_of_scope"])
    kept = UUID(spec["items"]["REQ-001"]["id"])
    gone = UUID(spec["items"]["REQ-004"]["id"])
    async with app.state.session_factory() as session:
        replaces = await session.scalar(
            select(TraceLinkRow).where(
                TraceLinkRow.link_type == "supersedes",
                TraceLinkRow.source_item_id == kept,
                TraceLinkRow.target_item_id == gone,
                TraceLinkRow.deleted_at.is_(None),
            )
        )
    assert replaces is not None


def _requirement(key: str) -> dict[str, Any]:
    return {"item_id": f"i-{key}", "key": key, "content": {"title": f"Title {key}"}}


def _proposal(key: str, **ground: str) -> WithdrawalDraft:
    return WithdrawalDraft.model_validate({"requirement": key, "reason": "Why.", **ground})


def test_the_words_of_a_question_are_not_words_of_the_user() -> None:
    said = withdrawal.words_of_the_user(
        [
            {
                "feedback": f"{review.ANSWERS_HEADING}\n"
                "- Should the app remove the payments? No, keep them",
                "automatic": False,
            },
            {"feedback": "Taken by itself: drop the games", "automatic": True},
        ],
        ["Leave the news out."],
    )

    live = {key: _requirement(key) for key in ("REQ-001", "REQ-002", "REQ-003")}
    accepted, refused = withdrawal.judge(
        [
            _proposal("REQ-001", asked_by_user="remove the payments"),
            _proposal("REQ-002", asked_by_user="drop the games"),
            _proposal("REQ-003", asked_by_user="Leave the news out."),
        ],
        live=live,
        written=set(),
        flagged=set(),
        said=said,
    )

    assert [entry.key for entry in accepted] == ["REQ-003"]
    assert [key for key, _why in refused] == ["REQ-001", "REQ-002"]


def test_a_merge_needs_an_issue_and_a_requirement_that_stays() -> None:
    live = {key: _requirement(key) for key in ("REQ-001", "REQ-002", "REQ-003", "REQ-004")}

    accepted, refused = withdrawal.judge(
        [
            _proposal("REQ-001", covered_by="REQ-004"),
            _proposal("REQ-002", covered_by="REQ-004"),  # no issue flags it
            _proposal("REQ-003", covered_by="REQ-001"),  # what covers it goes too
            _proposal("REQ-009", covered_by="REQ-004"),  # no such requirement
        ],
        live=live,
        written=set(),
        flagged={"REQ-001", "REQ-003"},
        said=[],
    )

    assert [(entry.key, entry.covered_by) for entry in accepted] == [("REQ-001", "REQ-004")]
    assert [key for key, _why in refused] == ["REQ-002", "REQ-003", "REQ-009"]


def test_a_requirement_written_again_in_the_same_pass_is_not_taken_out() -> None:
    accepted, refused = withdrawal.judge(
        [_proposal("REQ-001", asked_by_user="take it out")],
        live={"REQ-001": _requirement("REQ-001")},
        written={"REQ-001"},
        flagged=set(),
        said=["please take it out"],
    )

    assert not accepted
    assert refused


def test_the_line_of_a_withdrawal_stays_until_the_requirement_stands_again() -> None:
    kept = ["Search: The user does not want it."]

    carried = withdrawal.out_of_scope_with(["Billing"], kept, [], ["Booking"])
    restored = withdrawal.out_of_scope_with(["Billing"], kept, [], ["Search"])

    assert carried == ["Billing", *kept]
    assert restored == ["Billing"]
