"""A model stuck in a loop is stopped while it streams, not at the output token limit.

A real run repeated ". . ." for 133,000 characters in two calls of the corpus builder, nine
minutes each, and failed at the time limit of the step.
"""

from __future__ import annotations

import json
from typing import Any, cast
from uuid import uuid4

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from khoailanggraph.agents.requirements_engineering import nodes
from khoailanggraph.llm.usage import RUNAWAY_WINDOW, RunawayReplyError, UsageHandler


class _Streaming(BaseChatModel):
    """A model that streams the same piece many times in its first `loops` calls."""

    piece: str = ". "
    loops: int = 1
    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "streaming-test"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls += 1
        if self.calls <= self.loops:
            for _ in range(100_000):
                run_manager.on_llm_new_token(self.piece)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="done"))])


@pytest.mark.parametrize("piece", [". ", "\r", "\n  "])
def test_a_reply_that_loops_stops_the_call(piece: str) -> None:
    model = _Streaming(piece=piece)

    with pytest.raises(RunawayReplyError):
        model.invoke([HumanMessage(content="hi")], config={"callbacks": [UsageHandler()]})


def test_a_long_document_is_not_taken_for_a_loop() -> None:
    seen: list[str] = []
    handler = UsageHandler(on_text=seen.append)
    document = json.dumps(
        [{"ref": f"R{i}", "text": " " * 200 + "." * 200, "keys": []} for i in range(100)]
    )

    for start in range(0, len(document), 7):
        handler.on_llm_new_token(document[start : start + 7], run_id=uuid4())

    assert len(document) > RUNAWAY_WINDOW * 5
    assert "".join(seen) == document


def test_a_failure_to_show_the_text_does_not_fail_the_call() -> None:
    def broken(_text: str) -> None:
        raise OSError

    UsageHandler(on_text=broken).on_llm_new_token("a word", run_id=uuid4())


def test_a_turn_with_tools_that_loops_is_asked_again() -> None:
    model = _Streaming(loops=1)

    answer = nodes._chat_turn("corpus_builder", cast("Any", {}), model, [HumanMessage("hi")])

    assert answer.content == "done"
    assert model.calls == 2


def test_a_turn_that_loops_every_time_fails() -> None:
    model = _Streaming(loops=99)

    with pytest.raises(RunawayReplyError):
        nodes._chat_turn("corpus_builder", cast("Any", {}), model, [HumanMessage("hi")])

    assert model.calls == nodes._LLM_PARSE_ATTEMPTS
