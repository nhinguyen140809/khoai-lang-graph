"""How a run pauses at a review, continues from the answer, and stops: the executor over HTTP."""

from __future__ import annotations

import asyncio
import json as jsonlib
import time
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import patch
from uuid import UUID, uuid4

from sqlalchemy import select

import khoailanggraph.modules.model_access.infrastructure.factory as llm_factory
from khoailanggraph.composition import document_search
from khoailanggraph.composition.container import container_of
from khoailanggraph.modules.accounts.infrastructure.tables import UserRow
from khoailanggraph.modules.runs.infrastructure.tables import (
    DirectiveRow,
    HumanDecisionRow,
    RunEventRow,
)
from khoailanggraph.modules.usage import BudgetPeriod
from khoailanggraph.modules.usage.infrastructure.tables import BudgetRow
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.research.corpus_search import SEARCH_TOOL
from khoailanggraph.shared.search.contract import DocumentSearch, SearchResult
from support.api_helpers import TASK
from support.api_runs import (
    app,
    client,
    open_thread,
    pending_interrupt,
    resume_run,
    send_task,
)
from support.fake_data import DemoData, plan_answer

__all__ = ["app", "client"]

if TYPE_CHECKING:
    from collections.abc import Sequence

    import pytest
    from fastapi import FastAPI
    from httpx import AsyncClient

    from khoailanggraph.shared.search.contract import SearchOptions

LATEST_VERSION = latest_definition().version


async def test_a_run_pauses_at_a_review_and_waits_for_the_user(client: AsyncClient) -> None:
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_personas"]))["run"]

    assert run["status"] == "interrupted"
    interrupt = await pending_interrupt(client, run["id"])
    assert interrupt["node"] == "checkpoint_personas"
    assert [ref["kind"] for ref in interrupt["review_artifacts"]] == ["persona_catalog"]
    assert [option["key"] for option in interrupt["options"]] == ["approve", "other"]
    thread = (await client.get(f"/threads/{thread_id}")).json()
    assert thread["active_run_id"] == run["id"]


async def _listen(app: FastAPI, client: AsyncClient, path: str, seconds: float) -> str:
    """What the SSE route sends in `seconds`, read at the ASGI level: a transport of the test
    client waits for the end of a response, which a stream that stays open never has."""
    cookies = "; ".join(f"{cookie.name}={cookie.value}" for cookie in client.cookies.jar)
    # The path is one of the API, as the client would send it under its base URL.
    full_path = client.base_url.path.rstrip("/") + path
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": full_path,
        "raw_path": full_path.encode(),
        "query_string": b"",
        "headers": [(b"host", b"testserver"), (b"cookie", cookies.encode())],
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
        "state": {},
    }
    received: list[bytes] = []

    async def receive() -> dict[str, Any]:
        await asyncio.sleep(3600)
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.body":
            received.append(message.get("body", b""))

    try:
        async with asyncio.timeout(seconds):
            await app(scope, receive, send)  # type: ignore[arg-type]
    except TimeoutError:
        pass
    return b"".join(received).decode()


async def test_the_stream_of_a_paused_run_sends_each_event_once_and_stays_open(
    client: AsyncClient, app: FastAPI
) -> None:
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_personas"]))["run"]

    text = await _listen(app, client, f"/runs/{run['id']}/stream", 1.5)

    ids = [line[4:] for line in text.splitlines() if line.startswith("id: ")]
    assert ids
    assert len(ids) == len(set(ids))
    assert "event: done" not in text
    assert text.count("event: interrupt") == 1


async def test_the_answer_continues_the_run_from_the_chosen_option(client: AsyncClient) -> None:
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_personas"]))["run"]
    interrupt = await pending_interrupt(client, run["id"])

    response = await resume_run(client, run["id"], interrupt, option="approve")

    assert response.status_code == 202
    finished = (await client.get(f"/runs/{run['id']}")).json()
    assert finished["status"] == "succeeded"
    resolved = next(
        entry
        for entry in (await client.get(f"/runs/{run['id']}/interrupts")).json()["items"]
        if entry["node"] == "checkpoint_personas"
    )
    assert resolved["status"] == "resolved"
    assert resolved["decision"]["option"] == "approve"
    assert resolved["decision"]["decided_by"] is not None
    catalog = next(
        a
        for a in (await client.get(f"/projects/{run['project_id']}/artifacts")).json()["items"]
        if a["kind"] == "persona_catalog"
    )
    assert catalog["review_status"] == "approved"
    steps = (await client.get(f"/runs/{run['id']}/steps", params={"limit": 200})).json()
    assert max(step["usage"]["output_tokens"] for step in steps["items"]) > 0
    assert finished["usage"]["output_tokens"] > 0


async def test_a_bad_answer_is_refused_and_a_second_answer_conflicts(client: AsyncClient) -> None:
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_personas"]))["run"]
    interrupt = await pending_interrupt(client, run["id"])

    wrong_option = await resume_run(client, run["id"], interrupt, option="nope")
    assert wrong_option.status_code == 422
    assert wrong_option.json()["errors"][0]["field"] == "option"
    unknown = await client.post(
        f"/runs/{run['id']}/resume", json={"interrupt_id": str(uuid4()), "option": "approve"}
    )
    assert unknown.status_code == 404

    assert (await resume_run(client, run["id"], interrupt, option="approve")).status_code == 202
    again = await resume_run(client, run["id"], interrupt, option="approve")
    assert again.status_code == 409


async def test_rejecting_with_feedback_sends_the_run_back_with_a_directive(
    client: AsyncClient, app: FastAPI
) -> None:
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_analysis"]))["run"]
    interrupt = await pending_interrupt(client, run["id"])
    assert interrupt["node"] == "checkpoint_analysis"

    without = await resume_run(client, run["id"], interrupt, option="reject_reanalyse")
    assert without.status_code == 422
    assert without.json()["errors"][0]["field"] == "feedback"

    response = await resume_run(
        client, run["id"], interrupt, option="reject_reanalyse", feedback="Merge the duplicates."
    )

    assert response.status_code == 202
    again = (await client.get(f"/runs/{run['id']}")).json()
    assert again["status"] == "interrupted"  # the analyst ran again and the review waits again
    second = await pending_interrupt(client, run["id"])
    assert second["id"] != interrupt["id"]
    async with container_of(app).session_factory()() as session:
        directives = (
            await session.scalars(
                select(DirectiveRow).where(DirectiveRow.run_id == UUID(run["id"]))
            )
        ).all()
    human = [d for d in directives if d.human_decision_id is not None]
    assert [d.instruction for d in human] == ["Merge the duplicates."]
    assert human[0].issued_by_step_id is None


async def test_a_run_is_cancelled_while_it_waits(client: AsyncClient, app: FastAPI) -> None:
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_personas"]))["run"]

    response = await client.post(f"/runs/{run['id']}/cancel")

    assert response.status_code == 202
    assert response.json()["status"] == "cancelled"
    interrupts = (await client.get(f"/runs/{run['id']}/interrupts")).json()["items"]
    assert [entry["status"] for entry in interrupts] == ["cancelled"]
    async with container_of(app).session_factory()() as session:
        done = (
            await session.scalars(
                select(RunEventRow).where(
                    RunEventRow.run_id == UUID(run["id"]), RunEventRow.type == "done"
                )
            )
        ).all()
    assert len(done) == 1
    thread = (await client.get(f"/threads/{thread_id}")).json()
    assert thread["active_run_id"] is None


async def test_the_step_limit_fails_the_run(client: AsyncClient) -> None:
    thread_id = await open_thread(client)
    body = await send_task(client, thread_id, [])
    assert body["run"]["status"] == "succeeded"
    second_thread = (await client.post(f"/projects/{body['run']['project_id']}/threads")).json()[
        "id"
    ]

    response = await client.post(
        f"/threads/{second_thread}/messages",
        json={"content": "More", "run_config": {"max_steps": 2, "review_checkpoints": []}},
    )

    run = response.json()["run"]
    assert run["status"] == "failed"
    assert run["error"]["code"] == "step_limit_exceeded"
    assert run["step_count"] == 2


async def test_a_spent_budget_refuses_new_work(client: AsyncClient, app: FastAPI) -> None:
    thread_id = await open_thread(client)
    async with container_of(app).session_factory()() as session:
        user = (await session.scalars(select(UserRow))).one()
        session.add(BudgetRow(user_id=user.id, period=BudgetPeriod.MONTH, limit_usd=0.0))
        await session.commit()

    response = await client.post(f"/threads/{thread_id}/messages", json={"content": TASK})

    assert response.status_code == 429
    assert response.json()["code"] == "budget_exceeded"


async def test_a_repeated_request_with_the_same_key_gets_the_first_response(
    client: AsyncClient,
) -> None:
    thread_id = await open_thread(client)
    headers = {"Idempotency-Key": "key-1"}
    first = await client.post(
        f"/threads/{thread_id}/messages",
        json={"content": TASK, "run_config": {"review_checkpoints": []}},
        headers=headers,
    )
    second = await client.post(
        f"/threads/{thread_id}/messages",
        json={"content": TASK, "run_config": {"review_checkpoints": []}},
        headers=headers,
    )

    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    runs = (await client.get(f"/threads/{thread_id}/runs")).json()["items"]
    assert len(runs) == 1
    other = await client.post(
        "/projects", json={"name": "x"}, headers=headers
    )  # same key, another request
    assert other.status_code == 422


async def test_a_later_message_starts_a_run_at_the_intent_router(client: AsyncClient) -> None:
    thread_id = await open_thread(client)
    first = (await send_task(client, thread_id, []))["run"]
    assert first["status"] == "succeeded"

    second = (
        await client.post(
            f"/threads/{thread_id}/messages",
            json={"content": "Also support alumni.", "run_config": {"review_checkpoints": []}},
        )
    ).json()["run"]

    assert second["number"] == 2
    steps = (await client.get(f"/runs/{second['id']}/steps", params={"limit": 200})).json()
    assert steps["items"][0]["node"] == "intent_router"


async def _events(app: FastAPI, run_id: str, kind: str) -> list[RunEventRow]:
    async with container_of(app).session_factory()() as session:
        return list(
            (
                await session.scalars(
                    select(RunEventRow)
                    .where(RunEventRow.run_id == UUID(run_id), RunEventRow.type == kind)
                    .order_by(RunEventRow.sequence)
                )
            ).all()
        )


async def test_the_text_a_node_generates_and_the_tools_it_calls_are_events(
    client: AsyncClient, app: FastAPI
) -> None:
    run = (await send_task(client, await open_thread(client), []))["run"]

    tokens = await _events(app, run["id"], "token")
    tools = await _events(app, run["id"], "tool_call")

    assert tokens
    first = jsonlib.loads(tokens[0].data_json)
    assert first["text"]
    # The router and the planner hand in their work through tools, which stream no text here.
    assert first["node"] == "corpus_builder"
    assert tokens[0].step_id is not None
    assert str(tokens[0].step_id) == first["step_id"]
    called = [jsonlib.loads(event.data_json)["tool"] for event in tools]
    assert "research_search" in called
    search = next(e for e in tools if jsonlib.loads(e.data_json)["tool"] == "research_search")
    assert jsonlib.loads(search.data_json)["args"]["queries"]
    sequences = [event.sequence for event in [*tokens, *tools]]
    assert len(sequences) == len(set(sequences))


def _set_runs(app: FastAPI, **values: timedelta) -> None:
    runs = container_of(app).settings().runs.model_copy(update=values)
    container_of(app).settings.override(
        container_of(app).settings().model_copy(update={"runs": runs})
    )


async def test_a_step_that_runs_too_long_fails_the_run_with_timeout(
    app: FastAPI, client: AsyncClient
) -> None:
    _set_runs(app, step_timeout=timedelta(0))

    run = (await send_task(client, await open_thread(client), []))["run"]

    assert run["status"] == "failed"
    assert run["error"]["code"] == "timeout"


async def test_a_tool_that_runs_too_long_fails_the_run_with_timeout(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_runs(app, tool_timeout=timedelta(milliseconds=50))

    class FakeSlowSearch(DocumentSearch):
        def search(
            self,
            queries: Sequence[str],
            options: SearchOptions | None = None,
            *,
            deadline: float | None = None,
        ) -> SearchResult:
            time.sleep(0.5)
            return SearchResult([])

    monkeypatch.setattr(document_search, "run_search_builder", lambda *_: FakeSlowSearch())

    run = (await send_task(client, await open_thread(client), []))["run"]

    assert run["status"] == "failed"
    assert run["error"]["code"] == "timeout", run["error"]
    assert "research_search" in run["error"]["message"]


async def test_a_step_keeps_the_notes_it_wrote_and_the_stream_sends_each_one(
    client: AsyncClient, app: FastAPI
) -> None:
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_personas"]))["run"]

    steps = (await client.get(f"/runs/{run['id']}/steps")).json()["items"]
    planner = next(step for step in steps if step["node"] == "planner")
    text = await _listen(app, client, f"/runs/{run['id']}/stream", 1.5)

    # A loop hands in only its findings: what it did, the user read while it worked.
    assert [(note["kind"], note["text"]) for note in planner["notes"]] == [
        ("finding", "The idea does not say who **approves** a session."),
    ]
    assert all(note["created_at"].endswith("Z") for note in planner["notes"])
    assert text.count("event: step_note") >= len(planner["notes"])
    corpus = next(step for step in steps if step["node"] == "corpus_builder")
    searched = [note for note in corpus["notes"] if note["tool"] == SEARCH_TOOL]
    assert len(searched) == 2, "one note for each search that the agent made"
    assert {note["tool"] for note in corpus["notes"]} == {SEARCH_TOOL, "sources_select"}, (
        "and one for each page that it kept"
    )
    assert {note["tool"] for note in searched} == {SEARCH_TOOL}
    # The notes of a step come before its end, and its report comes after them.
    planner_end = text.index("event: node_end", text.index('"node": "planner"'))
    assert text.index("event: step_note") < planner_end


async def test_the_questions_of_the_agent_and_the_review_are_separate_interrupts(
    client: AsyncClient,
) -> None:
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["persona_generator", "checkpoint_personas"]))["run"]

    ask = await pending_interrupt(client, run["id"])

    assert (ask["node"], ask["purpose"]) == ("persona_generator", "ask")
    assert ask["review_artifacts"] == []
    (question,) = ask["questions"]
    assert question["source"] == "agent"
    assert question["key"] == "focus"
    assert question["default_answer"]["choice_keys"] == ["students"]
    assert [choice["key"] for choice in question["choices"]] == ["students", "mentors", "other"]

    assert ask["options"] == [], "an ask has no option: its form is the questions"
    assert (await resume_run(client, run["id"], ask)).status_code == 202
    review = await pending_interrupt(client, run["id"])

    assert (review["node"], review["purpose"]) == ("checkpoint_personas", "review")
    assert review["questions"] == [], "a review holds the documents and no question"
    assert review["review_artifacts"]
    assert review["prompt"].startswith("I proposed the interviewees.")


async def test_the_planner_asks_inside_its_loop_and_plans_from_the_answers(
    client: AsyncClient,
) -> None:
    asked_by_the_planner: list[str] = []
    seen_by_the_plan: list[str] = []

    class AskingPlannerData(DemoData):
        @staticmethod
        def PlannerQuestions(system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            asked_by_the_planner.append(user)
            return {
                "questions": [
                    {
                        "key": "login",
                        "kind": "single_select",
                        "prompt": "How do students sign in?",
                        "choices": [
                            {"key": "campus", "label": "With their campus account"},
                            {"key": "own", "label": "With an account of this app"},
                        ],
                        "default_choice_keys": ["campus"],
                    }
                ],
            }

        @staticmethod
        def PlannerOutput(system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            seen_by_the_plan.append(user)
            return plan_answer(system, user, call_number)

    thread_id = await open_thread(client)
    with patch.object(llm_factory, "make_demo_data", lambda _name, cls=AskingPlannerData: cls()):
        run = (await send_task(client, thread_id, ["planner"]))["run"]

        assert run["status"] == "interrupted"
        ask = await pending_interrupt(client, run["id"])
        planned_before_the_answers = list(seen_by_the_plan)

        accepted = await resume_run(
            client,
            run["id"],
            ask,
            answers={"login": {"choice_keys": ["own"], "text": None, "number": None}},
        )

    assert ask["node"] == "planner"
    assert ask["review_artifacts"] == [], "there is no plan yet: the questions come first"
    assert ask["options"] == []
    (question,) = ask["questions"]
    assert (question["key"], question["default_answer"]["choice_keys"]) == ("login", ["campus"])
    assert planned_before_the_answers == [], "the plan is not written before the answers"
    assert accepted.status_code == 202
    finished = (await client.get(f"/runs/{run['id']}")).json()
    assert finished["status"] == "succeeded"
    # The turns before the question come back from the record: the model is asked them once.
    assert len(asked_by_the_planner) == 1
    (planned,) = seen_by_the_plan
    assert "How do students sign in? With an account of this app" in planned
    steps = (await client.get(f"/runs/{run['id']}/steps", params={"limit": 200})).json()
    assert [step["node"] for step in steps["items"]][:3] == [
        "intent_router",
        "planner",
        "corpus_builder",
    ]


async def test_the_router_asks_about_an_unclear_message_and_routes_on_the_answer(
    client: AsyncClient,
) -> None:
    routed_from: list[str] = []

    class AskingRouterData(DemoData):
        @staticmethod
        def RouterQuestions(system: str, user: str, call_number: int) -> dict[str, Any] | None:  # noqa: N802 - schema name
            if "Change the limit." not in user:
                return None  # the idea of the product is the planner's to ask about
            return {
                "questions": [
                    {
                        "key": "limit",
                        "kind": "single_select",
                        "prompt": "Which limit do you mean?",
                        "choices": [
                            {"key": "length", "label": "How long a room is booked"},
                            {"key": "ahead", "label": "How far ahead a room is booked"},
                        ],
                        "default_choice_keys": ["length"],
                    }
                ],
            }

        @staticmethod
        def IntentDirectiveOutput(system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            routed_from.append(user)
            return dict(DemoData.IntentDirectiveOutput(system, user, call_number))

    thread_id = await open_thread(client)
    with patch.object(llm_factory, "make_demo_data", lambda _name, cls=AskingRouterData: cls()):
        first = (await send_task(client, thread_id, ["intent_router"]))["run"]
        assert (await client.get(f"/runs/{first['id']}")).json()["status"] == "succeeded"
        routed_from.clear()
        sent = await client.post(
            f"/threads/{thread_id}/messages",
            json={
                "content": "Change the limit.",
                "run_config": {"review_checkpoints": ["intent_router"]},
            },
        )
        run = sent.json()["run"]
        ask = await pending_interrupt(client, run["id"])
        routed_before_the_answer = list(routed_from)
        accepted = await resume_run(
            client,
            run["id"],
            ask,
            answers={"limit": {"choice_keys": ["ahead"], "text": None, "number": None}},
        )

    assert ask["node"] == "intent_router"
    assert [question["key"] for question in ask["questions"]] == ["limit"]
    assert routed_before_the_answer == [], "the message is routed after the answer"
    assert accepted.status_code == 202
    ended = (await client.get(f"/runs/{run['id']}")).json()
    assert ended["status"] == "succeeded", ended["error"]
    (routed,) = routed_from
    assert "Which limit do you mean? How far ahead a room is booked" in routed


async def test_the_answers_to_the_questions_of_the_agent_are_checked_and_continue_the_run(
    client: AsyncClient,
) -> None:
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["persona_generator"]))["run"]
    interrupt = await pending_interrupt(client, run["id"])

    refused = await resume_run(
        client,
        run["id"],
        interrupt,
        answers={"focus": {"choice_keys": ["other"], "text": None, "number": None}},
    )
    accepted = await resume_run(
        client,
        run["id"],
        interrupt,
        answers={"focus": {"choice_keys": ["mentors"], "text": None, "number": None}},
    )

    assert refused.status_code == 422
    assert accepted.status_code == 202
    interrupts = (await client.get(f"/runs/{run['id']}/interrupts")).json()["items"]
    ask = next(item for item in interrupts if item["node"] == "persona_generator")
    assert ask["decision"]["answers"]["focus"]["choice_keys"] == ["mentors"]


async def test_an_answer_sent_with_fields_left_out_is_returned_with_all_of_them(
    client: AsyncClient, app: FastAPI
) -> None:
    """A client reads every field of an answer; the run could not be loaded when an answer had
    been stored as it was sent. An answer stored that way before is returned whole as well."""
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["persona_generator"]))["run"]
    interrupt = await pending_interrupt(client, run["id"])

    accepted = await resume_run(
        client, run["id"], interrupt, answers={"focus": {"choice_keys": ["mentors"]}}
    )

    assert accepted.status_code == 202
    whole = {"focus": {"choice_keys": ["mentors"], "text": None, "number": None}}
    interrupts = (await client.get(f"/runs/{run['id']}/interrupts")).json()["items"]
    ask = next(item for item in interrupts if item["node"] == "persona_generator")
    assert ask["decision"]["answers"] == whole

    async with container_of(app).session_factory()() as session:
        stored = (
            await session.scalars(
                select(HumanDecisionRow).where(HumanDecisionRow.interrupt_id == UUID(ask["id"]))
            )
        ).one()
        stored.answers_json = b'{"focus": {"choice_keys": ["mentors"]}}'
        await session.commit()
    interrupts = (await client.get(f"/runs/{run['id']}/interrupts")).json()["items"]
    ask = next(item for item in interrupts if item["node"] == "persona_generator")
    assert ask["decision"]["answers"] == whole


async def test_the_persona_generator_asks_inside_its_loop_and_writes_from_the_answer(
    client: AsyncClient,
) -> None:
    asked_by_the_generator: list[str] = []

    class RecordingData(DemoData):
        @staticmethod
        def PersonaQuestions(system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            asked_by_the_generator.append(user)
            return dict(DemoData.PersonaQuestions(system, user, call_number))

    thread_id = await open_thread(client)
    with patch.object(llm_factory, "make_demo_data", lambda _name, cls=RecordingData: cls()):
        run = (await send_task(client, thread_id, ["persona_generator", "checkpoint_personas"]))[
            "run"
        ]
        ask = await pending_interrupt(client, run["id"])
        answered = await resume_run(
            client,
            run["id"],
            ask,
            answers={"focus": {"choice_keys": ["mentors"], "text": None, "number": None}},
        )
        review = await pending_interrupt(client, run["id"])

    assert ask["node"] == "persona_generator"
    assert answered.status_code == 202
    assert review["node"] == "checkpoint_personas"
    # The turns before the question come back from the record: the model is asked them once.
    assert len(asked_by_the_generator) == 1
    steps = (await client.get(f"/runs/{run['id']}/steps", params={"limit": 200})).json()
    walked = [step["node"] for step in steps["items"]]
    assert walked.count("persona_generator") == 1, "the step that asked goes on after the answer"
    assert walked[walked.index("persona_generator") + 1] == "checkpoint_personas"


async def test_the_engineer_asks_inside_its_loop_and_writes_from_the_answer(
    client: AsyncClient,
) -> None:
    asked_by_the_engineer: list[str] = []
    seen_by_the_engineer: list[str] = []

    class RecordingData(DemoData):
        @staticmethod
        def EngineerQuestions(system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            asked_by_the_engineer.append(user)
            return {
                "questions": [
                    {
                        "key": "booking_window",
                        "kind": "single_select",
                        "prompt": "How far ahead may a student book a room?",
                        "choices": [
                            {"key": "week", "label": "One week"},
                            {"key": "day", "label": "One day"},
                        ],
                        "default_choice_keys": ["week"],
                    }
                ]
            }

        @staticmethod
        def EngineerOutput(system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            seen_by_the_engineer.append(user)
            return dict(DemoData.EngineerOutput(system, user, call_number))

    thread_id = await open_thread(client)
    with patch.object(llm_factory, "make_demo_data", lambda _name, cls=RecordingData: cls()):
        run = (await send_task(client, thread_id, ["requirement_engineer", "checkpoint_spec"]))[
            "run"
        ]
        ask = await pending_interrupt(client, run["id"])
        written_before_the_answers = list(seen_by_the_engineer)
        answered = await resume_run(
            client,
            run["id"],
            ask,
            answers={"booking_window": {"choice_keys": ["day"], "text": None, "number": None}},
        )
        review = await pending_interrupt(client, run["id"])

    assert ask["node"] == "requirement_engineer"
    assert [question["key"] for question in ask["questions"]] == ["booking_window"]
    assert written_before_the_answers == [], "no requirement is written before the answers"
    assert answered.status_code == 202
    assert review["node"] == "checkpoint_spec"
    # The turns before the question come back from the record: the model is asked them once.
    assert len(asked_by_the_engineer) == 1
    (written,) = seen_by_the_engineer
    assert "How far ahead may a student book a room? One day" in written
    steps = (await client.get(f"/runs/{run['id']}/steps", params={"limit": 200})).json()
    walked = [step["node"] for step in steps["items"]]
    assert walked.count("requirement_engineer") == 1, "the step that asked goes on after the answer"


async def test_something_else_needs_words_and_goes_to_the_intent_router_as_a_message(
    client: AsyncClient,
) -> None:
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_personas"]))["run"]
    interrupt = await pending_interrupt(client, run["id"])
    other = next(option for option in interrupt["options"] if option["key"] == "other")

    refused = await resume_run(client, run["id"], interrupt, option="other")
    accepted = await resume_run(
        client,
        run["id"],
        interrupt,
        option="other",
        feedback="Also interview a librarian.",
    )

    assert other["requires_feedback"] is True
    assert other["approves"] is False
    assert refused.status_code == 422
    assert accepted.status_code == 202
    messages = (await client.get(f"/threads/{thread_id}/messages")).json()["items"]
    said = [message for message in messages if message["content"] == "Also interview a librarian."]
    assert [message["author"] for message in said] == ["user"]
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        steps = (await client.get(f"/runs/{run['id']}/steps")).json()["items"]
        if any(step["node"] == "intent_router" for step in steps):
            break
        await asyncio.sleep(0.5)
    assert any(step["node"] == "intent_router" for step in steps)  # type: ignore[possibly-undefined]
