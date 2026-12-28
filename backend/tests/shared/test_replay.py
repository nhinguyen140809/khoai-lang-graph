"""The replay of a loop: a rerun of its step takes back the answers and the recorded reads that it
kept, and calls only for the turns that the step had not reached."""

from __future__ import annotations

from typing import TypedDict

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from khoailanggraph.shared.agents.chat_messages import (
    AssistantMessage,
    ToolCall,
    UserMessage,
)
from khoailanggraph.shared.agents.loop import AgentLoop, LoopKeeping, LoopLimits, LoopWords
from khoailanggraph.shared.agents.middleware.replay import CallStore, replayed_call
from khoailanggraph.shared.agents.tools import AgentTool, read_tool
from support.fake_model_client import FakeModelClient

LOOP_WORDS = LoopWords(
    refused=lambda _: "refused", unknown_tool=lambda _: "unknown", no_calls_left="no"
)
LIMITS = LoopLimits(max_turns=6, max_tool_calls=6)


class InMemoryCallStore(CallStore):
    """The kept results of one step, in a dict."""

    def __init__(self) -> None:
        self.results: dict[str, str] = {}

    def kept_result(self, call_key: str) -> str | None:
        return self.results.get(call_key)

    def keep_result(self, call_key: str, result: str) -> None:
        self.results[call_key] = result


class Read(BaseModel):
    """Read a page."""

    page: str


class ProcessStoppedError(Exception):
    """The process of the step stopped in the middle of the loop."""


def _read(page: str) -> AssistantMessage:
    return AssistantMessage(text="", tool_calls=(ToolCall(f"call-{page}", "Read", {"page": page}),))


def _answers() -> list[AssistantMessage]:
    return [_read("a"), _read("b"), _read("c"), AssistantMessage(text="done")]


def _reads(counted: list[str], *, recorded: bool) -> AgentTool:
    def run(call: Read) -> str:
        counted.append(call.page)
        return f"page {call.page}"

    return read_tool(Read, recorded=recorded)(run)


def _run(model: FakeModelClient, tool: AgentTool, calls: CallStore) -> str | None:
    loop = AgentLoop(model, [tool], LIMITS, LOOP_WORDS, keeping=LoopKeeping(calls=calls))
    return loop.run([UserMessage("go")]).answer


def test_a_rerun_asks_the_model_only_for_the_turns_that_the_step_had_not_reached() -> None:
    calls, reads = InMemoryCallStore(), list[str]()
    tool = _reads(reads, recorded=True)
    first, *rest = _answers()
    stopped = FakeModelClient(first, rest[0], ProcessStoppedError())
    with pytest.raises(ProcessStoppedError):
        _run(stopped, tool, calls)

    rerun = FakeModelClient(*rest[1:])
    answer = _run(rerun, tool, calls)

    assert answer == "done"
    assert len(rerun.read) == len(rest[1:])
    assert reads == ["a", "b", "c"]


def test_the_rerun_reads_what_the_model_read_before() -> None:
    calls, reads = InMemoryCallStore(), list[str]()
    tool = _reads(reads, recorded=True)
    first_model = FakeModelClient(*_answers())
    _run(first_model, tool, calls)

    rerun = FakeModelClient()
    _run(rerun, tool, calls)

    assert rerun.read == []
    assert reads == ["a", "b", "c"]


def test_a_tool_that_is_not_recorded_runs_again_in_a_rerun() -> None:
    calls, reads = InMemoryCallStore(), list[str]()
    tool = _reads(reads, recorded=False)
    _run(FakeModelClient(*_answers()), tool, calls)

    _run(FakeModelClient(), tool, calls)

    assert reads == ["a", "b", "c", "a", "b", "c"]


def test_a_call_outside_a_loop_runs_once_and_is_taken_back_after() -> None:
    calls, made = InMemoryCallStore(), list[str]()

    def search() -> str:
        made.append("search")
        return "hits"

    results = [replayed_call(calls, {"query": "rooms"}, search, str, str) for _ in range(2)]

    assert results == ["hits", "hits"]
    assert made == ["search"]


def test_without_a_store_the_call_runs_each_time() -> None:
    made: list[str] = []

    def search() -> str:
        made.append("search")
        return "hits"

    replayed_call(None, {"query": "rooms"}, search, str, str)
    replayed_call(None, {"query": "rooms"}, search, str, str)

    assert made == ["search", "search"]


class _StepState(TypedDict, total=False):
    answer: str | None


def test_a_loop_in_a_step_of_a_graph_keeps_no_state_of_its_own_in_the_saver() -> None:
    """The kept calls give a rerun its turns, so the agent of the loop leaves no state of its own
    in the saver of the graph that runs it, whatever durability that graph walks with."""
    saver = InMemorySaver()
    tool = _reads([], recorded=True)

    def step(state: _StepState) -> _StepState:
        kept = state.get("answer")
        return {"answer": kept or _run(FakeModelClient(*_answers()), tool, InMemoryCallStore())}

    graph = StateGraph(_StepState)
    graph.add_node("step", step)
    graph.add_edge(START, "step")
    graph.add_edge("step", END)
    config = RunnableConfig(configurable={"thread_id": "run"})

    walked = graph.compile(checkpointer=saver).invoke({}, config, durability="sync")

    namespaces = {kept.config["configurable"].get("checkpoint_ns") for kept in saver.list(None)}
    assert walked["answer"] == "done"
    assert namespaces == {""}
