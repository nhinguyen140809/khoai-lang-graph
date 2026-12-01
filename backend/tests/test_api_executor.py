"""How a run pauses at a review, continues from the answer, and stops: the executor over HTTP."""

from __future__ import annotations

import asyncio
import json as jsonlib
import time
from pathlib import Path
from tempfile import gettempdir
from typing import TYPE_CHECKING, Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.features.me.models import UserRow
from khoailanggraph.features.runs import service as runs_service
from khoailanggraph.features.runs.executor import REWORK_STEPS, RunWalker
from khoailanggraph.features.runs.models import DirectiveRow, RunEventRow
from khoailanggraph.llm import reset_model_cache
from khoailanggraph.main import create_app
from khoailanggraph.platform.db import (
    ensure_schema,
    make_async_engine,
    make_session_factory,
    make_sync_engine,
)
from khoailanggraph.settings import Settings, get_settings
from support.api_helpers import REGISTER, TASK
from support.fake_data import DemoData, _personas, _plain

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Sequence

    from fastapi import FastAPI

TEST_DB = Path(gettempdir()) / "khoailang-white-box-executor.db"
API = "/api/v1"


@pytest.fixture
async def app() -> AsyncIterator[FastAPI]:
    TEST_DB.unlink(missing_ok=True)
    settings = Settings(
        app_env="test",
        database_url=f"sqlite+aiosqlite:///{TEST_DB}",
        log_level="WARNING",
        log_format="json",
    )
    application = create_app(settings)
    engine = make_async_engine(settings)
    await ensure_schema(engine)
    application.state.session_factory = make_session_factory(engine)
    application.state.sync_engine = make_sync_engine(settings)
    try:
        yield application
    finally:
        await engine.dispose()
        application.state.sync_engine.dispose()
        TEST_DB.unlink(missing_ok=True)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
        headers={"Origin": "http://localhost:3000"},
    ) as http:
        yield http


async def _thread(client: AsyncClient) -> str:
    await client.post(f"{API}/auth/register", json=REGISTER)
    await client.post(f"{API}/auth/login", json={"email": REGISTER["email"], "password": "secret"})
    project = await client.post(f"{API}/projects", json={"name": "Mentors"})
    thread = await client.post(f"{API}/projects/{project.json()['id']}/threads")
    return str(thread.json()["id"])


async def _send(
    client: AsyncClient, thread_id: str, reviews: list[str] | None = None, **extra: Any
) -> dict[str, Any]:
    body: dict[str, Any] = {"content": TASK, **extra}
    if reviews is not None:
        body["run_config"] = {"review_checkpoints": reviews}
    response = await client.post(f"{API}/threads/{thread_id}/messages", json=body)
    assert response.status_code == 201, response.text
    return dict(response.json())


async def _pending(client: AsyncClient, run_id: str) -> dict[str, Any]:
    response = await client.get(f"{API}/runs/{run_id}/interrupts", params={"status": "pending"})
    items = response.json()["items"]
    assert len(items) == 1, items
    return dict(items[0])


async def _resume(client: AsyncClient, run_id: str, interrupt: dict[str, Any], **body: Any) -> Any:
    return await client.post(
        f"{API}/runs/{run_id}/resume", json={"interrupt_id": interrupt["id"], **body}
    )


async def _pending_review(client: AsyncClient, run_id: str) -> dict[str, Any]:
    """The review the run waits at. The questions that agents ask before it are answered with
    their defaults, as a user who has no wish about them does."""
    waiting = await _pending(client, run_id)
    while waiting["purpose"] == "ask":
        assert (await _resume(client, run_id, waiting)).status_code == 202
        waiting = await _pending(client, run_id)
    return waiting


async def test_a_run_pauses_at_a_review_and_waits_for_the_user(client: AsyncClient) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas"]))["run"]

    assert run["status"] == "interrupted"
    interrupt = await _pending_review(client, run["id"])
    assert interrupt["node"] == "checkpoint_personas"
    assert interrupt["allow_edits"] is True
    assert [ref["kind"] for ref in interrupt["review_artifacts"]] == ["persona_catalog"]
    assert [option["key"] for option in interrupt["options"]] == ["approve", "other"]
    thread = (await client.get(f"{API}/threads/{thread_id}")).json()
    assert thread["active_run_id"] == run["id"]


async def _listen(app: FastAPI, client: AsyncClient, path: str, seconds: float) -> str:
    """What the SSE route sends in `seconds`, read at the ASGI level: a transport of the test
    client waits for the end of a response, which a stream that stays open never has."""
    cookies = "; ".join(f"{cookie.name}={cookie.value}" for cookie in client.cookies.jar)
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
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
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas"]))["run"]

    text = await _listen(app, client, f"{API}/runs/{run['id']}/stream", 1.5)

    ids = [line[4:] for line in text.splitlines() if line.startswith("id: ")]
    assert ids
    assert len(ids) == len(set(ids))
    assert "event: done" not in text
    assert text.count("event: interrupt") == 1


async def test_the_answer_continues_the_run_from_the_chosen_option(client: AsyncClient) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas"]))["run"]
    interrupt = await _pending_review(client, run["id"])

    response = await _resume(client, run["id"], interrupt, option="approve")

    assert response.status_code == 202
    finished = (await client.get(f"{API}/runs/{run['id']}")).json()
    assert finished["status"] == "succeeded"
    resolved = next(
        entry
        for entry in (await client.get(f"{API}/runs/{run['id']}/interrupts")).json()["items"]
        if entry["node"] == "checkpoint_personas"
    )
    assert resolved["status"] == "resolved"
    assert resolved["decision"]["option"] == "approve"
    assert resolved["decision"]["decided_by"] is not None
    catalog = next(
        a
        for a in (await client.get(f"{API}/projects/{run['project_id']}/artifacts")).json()["items"]
        if a["kind"] == "persona_catalog"
    )
    assert catalog["review_status"] == "approved"
    steps = (await client.get(f"{API}/runs/{run['id']}/steps", params={"limit": 200})).json()
    assert max(step["usage"]["output_tokens"] for step in steps["items"]) > 0
    assert finished["usage"]["output_tokens"] > 0


async def test_a_bad_answer_is_refused_and_a_second_answer_conflicts(client: AsyncClient) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas"]))["run"]
    interrupt = await _pending_review(client, run["id"])

    wrong_option = await _resume(client, run["id"], interrupt, option="nope")
    assert wrong_option.status_code == 422
    assert wrong_option.json()["errors"][0]["field"] == "option"
    unknown = await client.post(
        f"{API}/runs/{run['id']}/resume", json={"interrupt_id": str(uuid4()), "option": "approve"}
    )
    assert unknown.status_code == 404

    assert (await _resume(client, run["id"], interrupt, option="approve")).status_code == 202
    again = await _resume(client, run["id"], interrupt, option="approve")
    assert again.status_code == 409


async def test_rejecting_with_feedback_sends_the_run_back_with_a_directive(
    client: AsyncClient, app: FastAPI
) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_analysis"]))["run"]
    interrupt = await _pending_review(client, run["id"])
    assert interrupt["node"] == "checkpoint_analysis"

    without = await _resume(client, run["id"], interrupt, option="reject_reanalyse")
    assert without.status_code == 422
    assert without.json()["errors"][0]["field"] == "feedback"

    response = await _resume(
        client, run["id"], interrupt, option="reject_reanalyse", feedback="Merge the duplicates."
    )

    assert response.status_code == 202
    again = (await client.get(f"{API}/runs/{run['id']}")).json()
    assert again["status"] == "interrupted"  # the analyst ran again and the review waits again
    second = await _pending_review(client, run["id"])
    assert second["id"] != interrupt["id"]
    async with app.state.session_factory() as session:
        directives = (
            await session.scalars(
                select(DirectiveRow).where(DirectiveRow.run_id == UUID(run["id"]))
            )
        ).all()
    human = [d for d in directives if d.human_decision_id is not None]
    assert [d.instruction for d in human] == ["Merge the duplicates."]
    assert human[0].issued_by_step_id is None


async def test_a_run_is_cancelled_while_it_waits(client: AsyncClient, app: FastAPI) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas"]))["run"]

    response = await client.post(f"{API}/runs/{run['id']}/cancel")

    assert response.status_code == 202
    assert response.json()["status"] == "cancelled"
    interrupts = (await client.get(f"{API}/runs/{run['id']}/interrupts")).json()["items"]
    assert [entry["status"] for entry in interrupts] == ["cancelled"]
    async with app.state.session_factory() as session:
        done = (
            await session.scalars(
                select(RunEventRow).where(
                    RunEventRow.run_id == UUID(run["id"]), RunEventRow.type == "done"
                )
            )
        ).all()
    assert len(done) == 1
    thread = (await client.get(f"{API}/threads/{thread_id}")).json()
    assert thread["active_run_id"] is None


async def test_the_step_limit_fails_the_run(client: AsyncClient) -> None:
    thread_id = await _thread(client)
    body = await _send(client, thread_id, [])
    assert body["run"]["status"] == "succeeded"
    second_thread = (
        await client.post(f"{API}/projects/{body['run']['project_id']}/threads")
    ).json()["id"]

    response = await client.post(
        f"{API}/threads/{second_thread}/messages",
        json={"content": "More", "run_config": {"max_steps": 2, "review_checkpoints": []}},
    )

    run = response.json()["run"]
    assert run["status"] == "failed"
    assert run["error"]["code"] == "step_limit_exceeded"
    # The step the limit stopped before is kept as failed: the run can be tried again from it.
    assert run["step_count"] == 3
    steps = (await client.get(f"{API}/runs/{run['id']}/steps")).json()["items"]
    assert [step["status"] for step in steps] == ["succeeded", "succeeded", "failed"]


async def test_a_spent_budget_refuses_new_work(client: AsyncClient, app: FastAPI) -> None:
    thread_id = await _thread(client)
    async with app.state.session_factory() as session:
        user = (await session.scalars(select(UserRow))).one()
        user.monthly_budget_usd = 0.0
        await session.commit()

    response = await client.post(f"{API}/threads/{thread_id}/messages", json={"content": TASK})

    assert response.status_code == 429
    assert response.json()["code"] == "budget_exceeded"


async def test_a_repeated_request_with_the_same_key_gives_the_first_answer(
    client: AsyncClient,
) -> None:
    thread_id = await _thread(client)
    headers = {"Idempotency-Key": "key-1"}
    first = await client.post(
        f"{API}/threads/{thread_id}/messages",
        json={"content": TASK, "run_config": {"review_checkpoints": []}},
        headers=headers,
    )
    second = await client.post(
        f"{API}/threads/{thread_id}/messages",
        json={"content": TASK, "run_config": {"review_checkpoints": []}},
        headers=headers,
    )

    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    runs = (await client.get(f"{API}/threads/{thread_id}/runs")).json()["items"]
    assert len(runs) == 1
    other = await client.post(
        f"{API}/projects", json={"name": "x"}, headers=headers
    )  # same key, another request
    assert other.status_code == 422


async def test_a_later_message_starts_a_run_at_the_intent_router(client: AsyncClient) -> None:
    thread_id = await _thread(client)
    first = (await _send(client, thread_id, []))["run"]
    assert first["status"] == "succeeded"

    second = (
        await client.post(
            f"{API}/threads/{thread_id}/messages",
            json={"content": "Also support alumni.", "run_config": {"review_checkpoints": []}},
        )
    ).json()["run"]

    assert second["number"] == 2
    steps = (await client.get(f"{API}/runs/{second['id']}/steps", params={"limit": 200})).json()
    assert steps["items"][0]["node"] == "intent_router"


async def test_a_user_over_the_request_limit_waits(app: FastAPI, client: AsyncClient) -> None:
    app.state.settings = app.state.settings.model_copy(update={"requests_per_minute": 3})
    await _thread(client)  # register and login, then the user is known

    answers = [await client.get(f"{API}/projects") for _ in range(6)]

    limited = [answer for answer in answers if answer.status_code == 429]
    assert limited
    assert limited[0].json()["code"] == "rate_limited"
    assert int(limited[0].headers["Retry-After"]) >= 1


async def test_a_user_edits_while_the_run_waits_and_the_run_goes_on_with_the_edit(
    client: AsyncClient,
) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_analysis"]))["run"]
    interrupt = await _pending_review(client, run["id"])
    analysis = interrupt["review_artifacts"][0]
    items = (await client.get(f"{API}/artifacts/{analysis['artifact_id']}/items")).json()["items"]
    target = next(item for item in items if item["kind"] == "analyzed_requirement")

    edited = await client.patch(
        f"{API}/items/{target['id']}",
        json={"content": {**target["content"], "statement": "Edited."}},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["version"] == target["version"] + 1
    too_far = await _resume(
        client,
        run["id"],
        interrupt,
        option="accept",
        modified_items=[{"item_id": target["id"], "version": 99}],
    )
    assert too_far.status_code == 422

    response = await _resume(
        client,
        run["id"],
        interrupt,
        option="accept",
        modified_items=[{"item_id": target["id"], "version": edited.json()["version"]}],
    )

    assert response.status_code == 202
    assert (await client.get(f"{API}/runs/{run['id']}")).json()["status"] == "succeeded"
    decision = (await client.get(f"{API}/runs/{run['id']}/interrupts")).json()["items"]
    resolved = next(entry for entry in decision if entry["id"] == interrupt["id"])
    assert resolved["decision"]["option"] == "accept"
    # Once the run has moved on, the review is over: edits are refused again.
    late = await client.patch(
        f"{API}/items/{target['id']}", json={"content": {**target["content"], "statement": "Late."}}
    )
    assert late.status_code == 409


async def _events(app: FastAPI, run_id: str, kind: str) -> list[RunEventRow]:
    async with app.state.session_factory() as session:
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
    run = (await _send(client, await _thread(client), []))["run"]

    tokens = await _events(app, run["id"], "token")
    tools = await _events(app, run["id"], "tool_call")

    assert tokens
    first = jsonlib.loads(tokens[0].data_json)
    assert first["text"]
    assert first["node"] == "intent_router"
    assert tokens[0].step_id is not None
    assert str(tokens[0].step_id) == first["step_id"]
    called = [jsonlib.loads(event.data_json)["tool"] for event in tools]
    assert "research_search" in called
    search = next(e for e in tools if jsonlib.loads(e.data_json)["tool"] == "research_search")
    assert jsonlib.loads(search.data_json)["args"]["queries"]
    sequences = [event.sequence for event in [*tokens, *tools]]
    assert len(sequences) == len(set(sequences))


async def test_a_step_that_runs_too_long_fails_the_run_with_timeout(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "node_timeout_seconds", 0.0)

    run = (await _send(client, await _thread(client), []))["run"]

    assert run["status"] == "failed"
    assert run["error"]["code"] == "timeout"


async def test_a_tool_that_runs_too_long_fails_the_run_with_timeout(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "tool_timeout_seconds", 0.05)

    def slow(_queries: object) -> list[dict[str, object]]:
        time.sleep(0.5)
        return []

    monkeypatch.setattr(runs_service, "make_research_search", lambda _settings: slow)

    run = (await _send(client, await _thread(client), []))["run"]

    assert run["status"] == "failed"
    assert run["error"]["code"] == "timeout", run["error"]
    assert "research_search" in run["error"]["message"]


async def test_a_step_keeps_the_notes_it_wrote_and_the_stream_sends_each_one(
    client: AsyncClient, app: FastAPI
) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas"]))["run"]

    steps = (await client.get(f"{API}/runs/{run['id']}/steps")).json()["items"]
    planner = next(step for step in steps if step["node"] == "planner")
    text = await _listen(app, client, f"{API}/runs/{run['id']}/stream", 1.5)

    # The planner first reads the idea for a question, then writes the plan in the same step.
    assert [(note["kind"], note["text"]) for note in planner["notes"]] == [
        ("doing", "I am working through what I was given."),
        ("doing", "I am listing who the idea affects."),
        ("finding", "The idea does not say who **approves** a session."),
    ]
    assert all(note["created_at"].endswith("Z") for note in planner["notes"])
    assert text.count("event: step_note") >= len(planner["notes"])
    corpus = next(step for step in steps if step["node"] == "corpus_builder")
    searched = [note for note in corpus["notes"] if note["kind"] == "tool"]
    assert len(searched) == 2, "one note for each search that the agent made"
    assert {note["tool"] for note in searched} == {"search"}
    # The notes of a step come before its end, and its report comes after them.
    planner_end = text.index("event: node_end", text.index('"node": "planner"'))
    assert text.index("event: step_note") < planner_end


async def test_the_questions_of_the_agent_and_the_review_are_separate_interrupts(
    client: AsyncClient,
) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["ask_personas", "checkpoint_personas"]))["run"]

    ask = await _pending(client, run["id"])

    assert (ask["node"], ask["purpose"]) == ("ask_personas", "ask")
    assert ask["review_artifacts"] == []
    (question,) = ask["questions"]
    assert question["source"] == "agent"
    assert question["key"] == "focus"
    assert question["default_answer"]["choice_keys"] == ["students"]
    assert [choice["key"] for choice in question["choices"]] == ["students", "mentors", "other"]

    assert ask["options"] == [], "an ask has no option: its form is the questions"
    assert (await _resume(client, run["id"], ask)).status_code == 202
    review = await _pending(client, run["id"])

    assert (review["node"], review["purpose"]) == ("checkpoint_personas", "review")
    assert review["questions"] == [], "a review holds the documents and no question"
    assert review["review_artifacts"]
    assert review["prompt"].startswith("I proposed the interviewees.")


async def test_the_planner_asks_before_the_plan_and_writes_it_from_the_answers(
    client: AsyncClient,
) -> None:
    seen_by_the_plan: list[str] = []

    class AskingPlannerData(DemoData):
        PlannerQuestionsOutput = staticmethod(
            lambda system, user, call_number: {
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
        )

        @staticmethod
        def PlannerOutput(system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            seen_by_the_plan.append(user)
            return _plain(system, user, call_number)

    thread_id = await _thread(client)
    with patch.object(llm_factory, "make_demo_data", lambda _name, cls=AskingPlannerData: cls()):
        reset_model_cache()
        run = (await _send(client, thread_id, ["checkpoint_plan"]))["run"]

        assert run["status"] == "interrupted"
        ask = await _pending(client, run["id"])

        assert (ask["node"], ask["purpose"]) == ("checkpoint_plan", "ask")
        assert ask["review_artifacts"] == [], "there is no plan yet: the questions come first"
        assert ask["options"] == []
        (question,) = ask["questions"]
        assert (question["key"], question["default_answer"]["choice_keys"]) == (
            "login",
            ["campus"],
        )
        assert seen_by_the_plan == [], "the plan is not written before the answers"

        accepted = await _resume(
            client,
            run["id"],
            ask,
            answers={"login": {"choice_keys": ["own"], "text": None, "number": None}},
        )
    reset_model_cache()

    assert accepted.status_code == 202
    finished = (await client.get(f"{API}/runs/{run['id']}")).json()
    assert finished["status"] == "succeeded"
    # The planner comes back with the answers as a part of the idea and writes the plan.
    # In the words of the choice, not its key.
    assert "How do students sign in?: With an account of this app" in seen_by_the_plan[0]
    steps = (await client.get(f"{API}/runs/{run['id']}/steps", params={"limit": 200})).json()
    assert [step["node"] for step in steps["items"]][:5] == [
        "intent_router",
        "planner",
        "checkpoint_plan",
        "planner",
        "corpus_builder",
    ]


async def test_the_answers_to_the_questions_of_the_agent_are_checked_and_continue_the_run(
    client: AsyncClient,
) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["ask_personas"]))["run"]
    interrupt = await _pending(client, run["id"])

    refused = await _resume(
        client,
        run["id"],
        interrupt,
        answers={"focus": {"choice_keys": ["other"], "text": None, "number": None}},
    )
    accepted = await _resume(
        client,
        run["id"],
        interrupt,
        answers={"focus": {"choice_keys": ["mentors"], "text": None, "number": None}},
    )

    assert refused.status_code == 422
    assert accepted.status_code == 202
    interrupts = (await client.get(f"{API}/runs/{run['id']}/interrupts")).json()["items"]
    ask = next(item for item in interrupts if item["node"] == "ask_personas")
    assert ask["decision"]["answers"]["focus"]["choice_keys"] == ["mentors"]


async def test_an_answer_sent_with_fields_left_out_is_returned_with_all_of_them(
    client: AsyncClient,
) -> None:
    """The chat could not load a run whose answers had been sent that way."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["ask_personas"]))["run"]
    interrupt = await _pending(client, run["id"])

    accepted = await _resume(
        client, run["id"], interrupt, answers={"focus": {"choice_keys": ["mentors"]}}
    )

    assert accepted.status_code == 202
    interrupts = (await client.get(f"{API}/runs/{run['id']}/interrupts")).json()["items"]
    ask = next(item for item in interrupts if item["node"] == "ask_personas")
    assert ask["decision"]["answers"] == {
        "focus": {"choice_keys": ["mentors"], "text": None, "number": None}
    }


async def test_something_else_needs_words_and_goes_to_the_intent_router_as_a_message(
    client: AsyncClient,
) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas"]))["run"]
    interrupt = await _pending_review(client, run["id"])
    other = next(option for option in interrupt["options"] if option["key"] == "other")

    refused = await _resume(client, run["id"], interrupt, option="other")
    accepted = await _resume(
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
    messages = (await client.get(f"{API}/threads/{thread_id}/messages")).json()["items"]
    said = [message for message in messages if message["content"] == "Also interview a librarian."]
    assert [message["author"] for message in said] == ["user"]
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        steps = (await client.get(f"{API}/runs/{run['id']}/steps")).json()["items"]
        if any(step["node"] == "intent_router" for step in steps):
            break
        await asyncio.sleep(0.5)
    assert any(step["node"] == "intent_router" for step in steps)


def test_the_answers_about_a_message_go_back_to_the_router_with_the_message() -> None:
    state: Any = {
        "initial_intent": "A booking app",
        "review_briefs": {"ask_message": {"message": "1. Change the limit"}},
    }
    RunWalker._settle_asked_idea("ask_message", "intent_router", state, ["- Which: length"])

    answered = state["review_briefs"]["ask_message"]["answered_message"]
    assert answered.startswith("1. Change the limit")
    assert "- Which: length" in answered
    assert state["initial_intent"] == "A booking app"

    blank: Any = {"review_briefs": {"ask_message": {"message": "1. Change it"}}}
    RunWalker._settle_asked_idea("ask_message", "intent_router", blank, [])
    assert (
        "left the questions unanswered" in blank["review_briefs"]["ask_message"]["answered_message"]
    )


def test_the_answers_about_the_idea_become_a_part_of_the_idea() -> None:
    state: Any = {"initial_intent": "A booking app", "review_briefs": {}}
    RunWalker._settle_asked_idea("checkpoint_plan", "planner", state, ["- Login: campus"])

    assert state["initial_intent"].endswith("Clarifications from the user:\n- Login: campus")
    assert state["review_briefs"] == {}


async def test_a_step_that_fails_takes_back_what_it_half_wrote(client: AsyncClient) -> None:
    """An analyst that stops after its first raw requirement leaves no half analysis behind: the
    project is put back to how it was before the step, as a retry of the step would, and the run
    names the stage of the step that failed."""
    from khoailanggraph.agents.requirements_engineering import nodes  # noqa: PLC0415

    def fail_after_the_first_write(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("the step broke after writing")

    thread_id = await _thread(client)
    with patch.object(nodes, "_supersede_each", fail_after_the_first_write):
        run = (await _send(client, thread_id, []))["run"]
    finished = (await client.get(f"{API}/runs/{run['id']}")).json()

    assert finished["status"] == "failed"
    assert finished["error"]["stage"] == "analysis"
    items = (
        await client.get(
            f"{API}/projects/{finished['project_id']}/items",
            params={"kind": "raw_requirement", "limit": 200},
        )
    ).json()["items"]
    assert items == [], "the raw requirement the failed step wrote is not left in the project"
    personas = (
        await client.get(
            f"{API}/projects/{finished['project_id']}/items",
            params={"kind": "persona", "limit": 200},
        )
    ).json()["items"]
    assert personas, "what the steps before it wrote stays"


async def test_an_answer_that_changes_the_interviewees_makes_them_again(
    client: AsyncClient,
) -> None:
    """Version 3: an answer about the interviewees that differs from what the persona generator
    proposed sends it back once, with the answer as its directive. The interviewee that the answer
    replaces is superseded, the others stay as they were, and the review that follows asks nothing
    again."""
    seen_by_the_generator: list[str] = []
    chosen: list[str] = []

    class RecordingData(DemoData):
        @staticmethod
        def GeneratorOutputV2(system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            seen_by_the_generator.append(user)
            draft = dict(_personas(system, user, call_number))
            if len(seen_by_the_generator) > 1:
                first = draft["personas"][0]
                draft["personas"] = [
                    {
                        **first,
                        "name": "Another voice",
                        "replaces": "PER-001",
                        "user_words": chosen[0],
                    }
                ]
            return draft

    thread_id = await _thread(client)
    with patch.object(llm_factory, "make_demo_data", lambda _name, cls=RecordingData: cls()):
        reset_model_cache()
        run = (await _send(client, thread_id, ["ask_personas"]))["run"]
        ask = await _pending(client, run["id"])
        (question,) = [q for q in ask["questions"] if q["key"] == "focus"]
        other = next(
            choice
            for choice in question["choices"]
            if choice["key"] not in question["default_answer"]["choice_keys"]
            and not choice.get("requires_text")
        )
        other_choice = other["key"]
        chosen.append(other["label"])
        accepted = await _resume(
            client,
            run["id"],
            ask,
            answers={"focus": {"choice_keys": [other_choice], "text": None, "number": None}},
        )
    reset_model_cache()

    assert accepted.status_code == 202
    finished = (await client.get(f"{API}/runs/{run['id']}")).json()
    assert finished["status"] == "succeeded", finished["error"]
    steps = (await client.get(f"{API}/runs/{run['id']}/steps", params={"limit": 200})).json()
    nodes_run = [step["node"] for step in steps["items"]]
    assert nodes_run.count("persona_generator") == 2
    assert "<directive>\n\n</directive>" in seen_by_the_generator[0], "nothing to follow at first"
    assert other_choice in seen_by_the_generator[1], "the second pass reads the answer"
    interrupts = (await client.get(f"{API}/runs/{run['id']}/interrupts")).json()["items"]
    asks = [item for item in interrupts if item["node"] == "ask_personas"]
    assert len(asks) == 1, "the answered questions are not asked a second time"
    project_id = finished["project_id"]
    personas = (
        await client.get(
            f"{API}/projects/{project_id}/items", params={"kind": "persona", "limit": 200}
        )
    ).json()["items"]
    found = [persona["review_status"] for persona in personas]
    assert len(found) == 4, "three stood, one was added in the place of one"
    assert found.count("superseded") == 1, "only the one the answer replaces leaves"


@pytest.mark.parametrize(("answered", "passes"), [(True, 2), (False, 1)], ids=["sent", "left out"])
async def test_only_a_question_left_out_asks_the_step_for_nothing(
    client: AsyncClient, answered: bool, passes: int
) -> None:
    """A default the user sends is what they ask for: an agent may offer as its default something
    it has not done (test run of 2026-12-01: three interviewees were never added)."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["ask_personas"]))["run"]
    ask = await _pending(client, run["id"])
    (question,) = [q for q in ask["questions"] if q["key"] == "focus"]

    answers = {"focus": question["default_answer"]} if answered else {}
    await _resume(client, run["id"], ask, answers=answers)

    steps = (await client.get(f"{API}/runs/{run['id']}/steps", params={"limit": 200})).json()
    assert [step["node"] for step in steps["items"]].count("persona_generator") == passes


async def test_the_answers_about_the_specification_are_written_into_it_before_the_review(
    client: AsyncClient,
) -> None:
    """Version 3: the questions of the requirement engineer are what its specification left open.
    The answers, a default one included, go back to it before the review, so the specification and
    the backlog say the same thing (seen on a real run: the backlog took the answer, the
    specification kept "the number the user sets", and the validator failed both)."""
    from support import fake_llm  # noqa: PLC0415

    seen_by_the_engineer: list[str] = []
    real_engineer = DemoData.EngineerOutput

    class RecordingData(DemoData):
        @staticmethod
        def EngineerOutput(system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            seen_by_the_engineer.append(user)
            return real_engineer(system, user, call_number)

    asking = {
        "prompt": "I wrote the specification. One number is yours to decide.",
        "options": [],
        "questions": [
            {
                "key": "list_size",
                "kind": "single_select",
                "prompt": "How many titles should the short list hold?",
                "choices": [{"key": "three", "label": "Three"}, {"key": "five", "label": "Five"}],
                "default_choice_keys": ["three"],
            }
        ],
    }
    thread_id = await _thread(client)
    with (
        patch.dict(fake_llm._REVIEWS, {"EngineerOutput": asking}),
        patch.object(llm_factory, "make_demo_data", lambda _name, cls=RecordingData: cls()),
    ):
        reset_model_cache()
        run = (await _send(client, thread_id, ["ask_spec"]))["run"]
        ask = await _pending(client, run["id"])
        assert ask["node"] == "ask_spec"
        (question,) = ask["questions"]
        await _resume(client, run["id"], ask, answers={"list_size": question["default_answer"]})
    reset_model_cache()

    finished = (await client.get(f"{API}/runs/{run['id']}")).json()
    assert finished["status"] == "succeeded", finished["error"]
    steps = (await client.get(f"{API}/runs/{run['id']}/steps", params={"limit": 200})).json()
    nodes_run = [step["node"] for step in steps["items"]]
    first = nodes_run.index("requirement_engineer")
    assert nodes_run[first : first + 3] == [
        "requirement_engineer",
        "ask_spec",
        "requirement_engineer",
    ]
    assert "How many titles should the short list hold? Three" in seen_by_the_engineer[1]
    interrupts = (await client.get(f"{API}/runs/{run['id']}/interrupts")).json()["items"]
    assert [item["node"] for item in interrupts].count("ask_spec") == 1, "asked once"


def test_the_step_limit_grows_with_what_the_user_asked_for() -> None:
    from types import SimpleNamespace  # noqa: PLC0415

    def walker(
        personas: int, max_steps: int = 80, outcomes: Sequence[Any] = (), messages: int = 0
    ) -> Any:
        return SimpleNamespace(
            config={
                "max_steps": max_steps,
                "parameters": {"target_personas_num": 3, "max_turns": 6},
            },
            state={
                "personas": [{"key": f"PER-{n}"} for n in range(personas)],
                "checkpoint_outcomes": list(outcomes),
            },
            _messages_midway=lambda: messages,
        )

    def answer(node: str, option: str = "", **extra: Any) -> dict[str, Any]:
        return {"node": node, "option": option, "feedback": "x", "automatic": False, **extra}

    limit = RunWalker._step_limit
    assert limit(walker(3)) == 80, "the interviewees of the run parameters fit the base limit"
    assert limit(walker(7)) == 80 + 4 * 14, "each interviewee more brings one interview of steps"
    assert limit(walker(2, max_steps=40)) == 40, "a lower limit chosen for the run stays"
    round_of_interviews = 3 * 14 + REWORK_STEPS
    again = answer("checkpoint_analysis", "reject_reinterview")
    assert limit(walker(3, outcomes=[again, again])) == 80 + 2 * round_of_interviews
    left = answer("ask_analysis", to_interviews=["AMB-001"])
    assert limit(walker(3, outcomes=[left])) == 80 + round_of_interviews
    redo = answer("checkpoint_spec", "not_ok")
    assert limit(walker(3, outcomes=[redo])) == 80 + REWORK_STEPS
    assert limit(walker(3, outcomes=[{**again, "automatic": True}])) == 80, "nobody asked for it"
    assert limit(walker(3, messages=1)) == 80 + round_of_interviews
