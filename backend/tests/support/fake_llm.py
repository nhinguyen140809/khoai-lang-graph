"""The deterministic chat model of the tests and the keyless demo.

`FakeChatModel` is a real LangChain chat model: nodes bind their structured
output schema as a tool, the model answers with a tool call built from the
demo dataset, and LangChain parses it back into the schema — the exact path a
real provider takes. A step that runs as a tool loop binds its tools: the
model then writes the same demo answer one kind of item per turn, all of the
kind in one call of its add tool, and hands in the rest with the tool that ends
the loop.

The dataset dispatches on the schema name and on the markers nodes embed in
their prompts (PERSONA/ROLE/TURN/TRANSCRIPT OF), so the interview
loop stays deterministic across runs.

A run maps a role to `fake:demo` via its run config to use this model.
"""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING, Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, ToolCall
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import BaseModel, ConfigDict, PrivateAttr

from support.demo_answers import invoke_demo
from support.fake_assistant_loop import assistant_turn, plays_assistant_loop
from support.fake_corpus_loop import corpus_turn, plays_corpus_loop
from support.fake_loop_turns import (
    asked_first,
    base_name,
    corrected_calls,
    decisions_read_first,
    is_submit_tool,
    items_read_first,
    next_turn_of_bound_tools,
    only_asks,
    only_reads_decisions,
    results_of,
    submit_tool,
    turns_of_loop,
    usage,
)

if TYPE_CHECKING:
    from collections.abc import Sequence


# Seconds that each call of the model waits before it answers: zero for the tests, raised by the
# demo server on request so that a run can be watched while it works.
_call_delay_seconds = 0.0


def set_call_delay(seconds: float) -> None:
    """Make every later call of the scripted model wait this long."""
    global _call_delay_seconds  # noqa: PLW0603 - one switch for the whole process
    _call_delay_seconds = max(seconds, 0.0)


# The key that LangChain passes to `bind_tools` when it asks for a structured answer.
STRUCTURED_OUTPUT_KEY = "ls_structured_output_format"


class DemoCalls:
    """Per-schema call history, shared through the demo object: the models that
    `bind_tools` clones hold the same history, so call numbers survive clones.
    It also holds the turns that a tool loop still has to send, since every turn
    of a loop binds its tools again."""

    __slots__ = ("counts", "loop_turns")

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.loop_turns: list[list[ToolCall]] = []

    def next_call(self, schema_name: str) -> int:
        self.counts[schema_name] = self.counts.get(schema_name, 0) + 1
        return self.counts[schema_name]


class FakeChatModel(BaseChatModel):
    """A chat model whose answers come from a demo dataset, never from a provider.

    The dataset object (and with it the per-schema call history) is shared by
    every clone `bind_tools` makes, so a run's calls count as one voice.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    demo: Any

    _bound_schema: type[BaseModel] | None = PrivateAttr(default=None)
    _loop_tools: tuple[type[BaseModel], ...] = PrivateAttr(default=())
    _in_loop: bool = PrivateAttr(default=False)

    @property
    def _llm_type(self) -> str:
        return "fake-demo"

    @property
    def answer_name(self) -> str:
        """The name of the answer that a request asks for: the schema bound, or what a loop hands
        in."""
        if self._bound_schema is not None:
            return self._bound_schema.__name__
        if plays_assistant_loop(self._loop_tools):
            return base_name(next(t for t in self._loop_tools if plays_assistant_loop((t,))))
        return base_name(submit_tool(self._loop_tools))

    @property
    def answer_form(self) -> dict[str, Any] | list[dict[str, Any]]:
        """The JSON schema of the answer, or those of the tools of a loop in their order."""
        if self._bound_schema is not None:
            return self._bound_schema.model_json_schema()
        return [tool.model_json_schema() for tool in self._loop_tools]

    def bind_tools(self, tools: Any, **kwargs: Any) -> FakeChatModel:
        """Remember the structured-output schema the caller binds, or the tools of a loop; a
        structured answer is asked with the format of the structured output."""
        clone = FakeChatModel(demo=self.demo, callbacks=self.callbacks)
        schemas = tuple(
            schema for schema in tools if isinstance(schema, type) and issubclass(schema, BaseModel)
        )
        hands_in = any(is_submit_tool(schema) for schema in schemas)
        # A loop that hands in nothing that the dataset answers whole, such as the search of the
        # corpus, is answered as one structured answer of its tool.
        if STRUCTURED_OUTPUT_KEY in kwargs or (len(schemas) == 1 and not hands_in):
            if len(schemas) != 1:
                msg = "FakeChatModel expects one Pydantic schema for a structured answer"
                raise ValueError(msg)
            clone._bound_schema = schemas[0]
        else:
            clone._loop_tools = schemas
            clone._in_loop = True
        return clone

    def _generate(
        self,
        messages: Sequence[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        if _call_delay_seconds:
            time.sleep(_call_delay_seconds)
        if self._in_loop and plays_corpus_loop(self._loop_tools):
            turn = corpus_turn(self.demo, self._loop_tools, messages)
            return ChatResult(generations=[ChatGeneration(message=turn)])
        if self._in_loop and plays_assistant_loop(self._loop_tools):
            return ChatResult(
                generations=[ChatGeneration(message=assistant_turn(self.demo, messages))]
            )
        if self._in_loop:
            return ChatResult(generations=[ChatGeneration(message=self._loop_turn(messages))])
        schema = self._bound_schema
        system = str(messages[0].content) if messages and messages[0].type == "system" else ""
        user = str(messages[-1].content) if messages else ""

        message: AIMessage
        if schema is None:
            message = AIMessage(content="Fake response without a bound schema.")
        else:
            name = schema.__name__
            # The decision of the assistant, asked as an answer once its loop gives no more turns,
            # is the schema that its tool hands in.
            asked = base_name(schema) if plays_assistant_loop((schema,)) else name
            answer = invoke_demo(self.demo, asked, system, user)
            if answer is None:
                # A model that has the tools it needs answers in words and calls none.
                return ChatResult(
                    generations=[ChatGeneration(message=AIMessage(content="I have what I need."))]
                )
            model = schema.model_validate(answer)
            message = AIMessage(
                content="",
                tool_calls=[
                    {"name": name, "args": model.model_dump(mode="json"), "id": f"call_{name}"}
                ],
                usage_metadata={
                    "input_tokens": len(system + user) // 4,
                    "output_tokens": len(str(model.model_dump(mode="json"))) // 4,
                    "total_tokens": (len(system + user) + len(str(model.model_dump(mode="json"))))
                    // 4,
                },
            )
        if run_manager is not None and schema is not None:
            # A real provider streams the arguments of the tool call piece by piece.
            text = json.dumps(message.tool_calls[0]["args"], ensure_ascii=False)
            for start in range(0, len(text), 400):
                piece = text[start : start + 400]
                run_manager.on_llm_new_token(
                    piece,
                    chunk=ChatGenerationChunk(message=AIMessageChunk(content=piece)),
                )
        return ChatResult(generations=[ChatGeneration(message=message)])

    def _turns_left(
        self, messages: Sequence[BaseMessage], turns: list[AIMessage], system: str, task: str
    ) -> list[list[ToolCall]]:
        """The turns of a loop that a new worker goes on with: written again from the start, with
        those that it already made left out."""
        done, written_from = turns, task
        if only_asks(done[0]) or only_reads_decisions(done[0]):
            done, written_from = done[1:], "\n".join([task, *results_of(done[0], messages)])
        whole = turns_of_loop(self.demo, self._loop_tools, system, written_from)
        return whole[len(done) :]

    def _loop_turn(self, messages: Sequence[BaseMessage]) -> AIMessage:
        """The next turn of a tool loop: on the first, the demo answer split into turns."""
        calls: DemoCalls | None = getattr(self.demo, "calls", None)
        if calls is None:
            msg = "a tool loop of the fake model needs the call history of the demo"
            raise ValueError(msg)
        if not any(is_submit_tool(tool) for tool in self._loop_tools):
            return AIMessage(content="I am done.")
        system = str(messages[0].content) if messages[0].type == "system" else ""
        # The task of the loop is the last message of the user before the first turn.
        task = str([message for message in messages if message.type == "human"][-1].content)
        turns = [message for message in messages if isinstance(message, AIMessage)]
        reads = items_read_first(self._loop_tools)
        if reads and not turns:
            return AIMessage(content="", tool_calls=reads, usage_metadata=usage(messages, reads))
        if reads and [call["id"] for call in turns[0].tool_calls] == [r["id"] for r in reads]:
            # What the reads returned stands for what the prompt no longer holds: the demo answer
            # is written from it, as if the first turn had not been.
            task = "\n".join([task, *results_of(turns[0], messages)])
            turns = turns[1:]
        if not turns:
            read = decisions_read_first(self.demo, self._loop_tools)
            asked = read or asked_first(self.demo, self._loop_tools, system, task)
            calls.loop_turns = (
                [asked] if asked else turns_of_loop(self.demo, self._loop_tools, system, task)
            )
        elif len(turns) == 1 and (only_reads_decisions(turns[0]) or only_asks(turns[0])):
            # What the user decided, or the answers of the user, are the result of the first turn:
            # the work is written from them. A run that stopped for the answers goes on with a new
            # model, so nothing of the first turn is kept here.
            first_result = str(messages[-1].content)
            calls.loop_turns = turns_of_loop(
                self.demo, self._loop_tools, system, f"{task}\n{first_result}"
            )
        elif not calls.loop_turns and not corrected_calls(self.demo, messages):
            calls.loop_turns = self._turns_left(messages, turns, system, task)
        corrected = corrected_calls(self.demo, messages)
        if corrected:
            return AIMessage(content="", tool_calls=corrected)
        turn = next_turn_of_bound_tools(calls.loop_turns, self._loop_tools)
        if turn is None:
            return AIMessage(content="I have handed in my work.")
        return AIMessage(content="", tool_calls=turn, usage_metadata=usage(messages, turn))
