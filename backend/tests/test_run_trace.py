"""The trace of a run: its steps, its calls to the models and its tools, as a developer reads it."""

from __future__ import annotations

import json
from collections import Counter
from typing import TYPE_CHECKING, Any

import httpx
import pytest
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from khoailanggraph.modules.model_access.infrastructure.tracing import with_trace
from khoailanggraph.shared.observability.logging import LogFormat, LogLevel, configure_logging
from khoailanggraph.shared.observability.tracing import OpenSpan, span
from support.api_runs import app, client, open_thread, pending_interrupt, resume_run, send_task
from support.fake_llm import FakeChatModel
from support.traces import attributes_of, kept_spans, named, parent_of

if TYPE_CHECKING:
    from httpx import AsyncClient
    from opentelemetry.sdk.trace import ReadableSpan

__all__ = ["app", "client"]

RUN = "invoke_workflow requirements_engineering"


def _walks(spans: Any, run_id: str) -> list[ReadableSpan]:
    return [s for s in named(spans, RUN) if attributes_of(s)["khoai.run_id"] == run_id]


async def test_every_model_and_tool_call_is_inside_the_step_that_made_it(
    client: AsyncClient,
) -> None:
    thread_id = await open_thread(client)
    with kept_spans() as spans:
        run = (await send_task(client, thread_id, []))["run"]
        walks = _walks(spans, run["id"])
        steps = [s for s in named(spans, "step ") if parent_of(spans, s) == walks[0]]
        calls = [*named(spans, "chat "), *named(spans, "execute_tool ")]
        parents = {getattr(parent_of(spans, call), "name", None) for call in calls}

    assert run["status"] == "succeeded", run["error"]
    assert len(walks) == 1
    assert attributes_of(walks[0])["gen_ai.conversation.id"] == thread_id
    assert len(steps) == run["step_count"]
    assert None not in parents
    assert {"step planner", "step corpus_builder", "step validator"} <= parents
    searched = [s for s in calls if s.name == "execute_tool research_search"]
    assert searched
    assert json.loads(str(attributes_of(searched[0])["gen_ai.tool.call.arguments"]))["queries"]


async def test_a_model_call_says_what_was_asked_returned_and_used(client: AsyncClient) -> None:
    with kept_spans() as spans:
        await send_task(client, await open_thread(client), [])
        calls = [attributes_of(call) for call in named(spans, "chat ")]
    answered = [call for call in calls if call["gen_ai.usage.output_tokens"]]
    assert answered
    for call in answered:
        assert call["gen_ai.request.model"] == "demo"
        assert "khoai.cost_usd" in call
        assert json.loads(str(call["gen_ai.input.messages"]))[0]["role"] == "system"
        parts = json.loads(str(call["gen_ai.output.messages"]))[0]["parts"]
        assert parts[0]["type"] == "tool_call"


async def test_a_step_says_how_much_it_saved(client: AsyncClient) -> None:
    with kept_spans() as spans:
        await send_task(client, await open_thread(client), [])
        analyst = named(spans, "step analyst")[0]
        saves = [event for event in analyst.events if event.name == "save"]
    assert len(saves) == 1
    saved = dict(saves[0].attributes or {})
    assert saved["items_created"]
    assert saved["links_created"]


async def test_a_run_that_waited_goes_on_in_another_trace_with_the_same_run_id(
    client: AsyncClient,
) -> None:
    with kept_spans() as spans:
        run = (await send_task(client, await open_thread(client), ["checkpoint_personas"]))["run"]
        waiting = await pending_interrupt(client, run["id"])
        await resume_run(client, run["id"], waiting, option="approve")
        walks = _walks(spans, run["id"])
    assert [attributes_of(walk)["khoai.resumed"] for walk in walks] == [False, True]
    assert len({walk.context.trace_id for walk in walks}) == 2


async def test_a_failed_call_is_kept_with_its_reason_and_the_retry_after_it(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    real: Any = getattr(FakeChatModel, "_generate")  # noqa: B009 - wrapped below
    asked: Counter[str] = Counter()

    def fails_once(self: FakeChatModel, *args: Any, **kwargs: Any) -> Any:
        schema = getattr(self._bound_schema, "__name__", "")
        asked[schema] += 1
        if schema == "PlannerOutput" and asked[schema] == 1:
            msg = "the gateway closed the connection"
            raise RuntimeError(msg)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(FakeChatModel, "_generate", fails_once)
    configure_logging(LogLevel.WARNING, LogFormat.JSON)
    with kept_spans() as spans:
        await send_task(client, await open_thread(client), [])
        failed = [call for call in named(spans, "chat ") if not call.status.is_ok]
        step = parent_of(spans, failed[0])
    assert len(failed) == 1
    assert "closed the connection" in str(failed[0].events[0].attributes)
    assert step is not None
    assert step.name == "step planner"
    assert "model answer failed" in [event.name for event in step.events]


async def test_the_key_of_a_provider_is_in_no_span(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-not-a-real-key")
    with kept_spans() as spans:
        await send_task(client, await open_thread(client), [])
        everything = "".join(s.to_json() for s in spans.get_finished_spans())
    assert everything
    assert "sk-not-a-real-key" not in everything


class _Answer(BaseModel):
    word: str


def test_the_client_of_a_provider_keeps_the_trace_when_tools_are_bound() -> None:
    def refuse(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "no such model"}})

    client = httpx.Client(transport=httpx.MockTransport(refuse))
    model = with_trace(
        ChatOpenAI(model="some-model", api_key="unused", http_client=client),
        "openai:some-model",
    )
    with kept_spans() as spans:
        for call in (model.with_structured_output(_Answer), model.bind_tools([_Answer])):
            with pytest.raises(Exception, match="no such model"):
                call.invoke("hello")
        assert [s.name for s in named(spans, "chat ")] == ["chat some-model"] * 2


def test_a_call_made_while_nothing_is_traced_leaves_nothing_behind() -> None:
    model = with_trace(FakeChatModel(demo=None), "fake:demo")
    model.invoke("hello")
    with kept_spans() as spans, span("work", {}, span_type=OpenSpan):
        pass
    assert [s.name for s in spans.get_finished_spans()] == ["work"]
