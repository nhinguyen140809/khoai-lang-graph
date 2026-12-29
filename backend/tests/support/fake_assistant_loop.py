"""How the fake chat model plays the loop of the assistant: each turn, the scripted assistant of the
dataset reads the prompt with the results of the reads so far, as `<tool_result>` blocks, and names
the reads to make or the decision to hand in."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from langchain_core.messages import AIMessage, BaseMessage, ToolCall, ToolMessage

from khoailanggraph.modules.workflow import ASSISTANCE
from khoailanggraph.shared.agents.tools import ToolErrorCode
from support.demo_answers import invoke_demo
from support.fake_loop_turns import usage

if TYPE_CHECKING:
    from collections.abc import Sequence

    from pydantic import BaseModel

# The schemas under which the dataset gives a move of the assistant, and its decision alone.
_STEP = "AssistantStep"
_DECISION = "AssistantDecision"
_RESULT = '<tool_result tool="{tool}">\n{content}\n</tool_result>'


def plays_assistant_loop(tools: Sequence[type[BaseModel]]) -> bool:
    """Whether the tools of a loop are those of the assistant."""
    return any(tool.__name__ == ASSISTANCE.answer_loop.answer_tool for tool in tools)


def assistant_turn(demo: Any, messages: Sequence[BaseMessage]) -> AIMessage:
    """The next turn of the loop of the assistant."""
    hand_in = ASSISTANCE.answer_loop.answer_tool
    turns = [message for message in messages if isinstance(message, AIMessage)]
    results = [message for message in messages if isinstance(message, ToolMessage)]
    last_results = results[-len(turns[-1].tool_calls) :] if turns and results else []
    if any(_refused(result, hand_in, turns) is None for result in last_results):
        return AIMessage(content="I have handed in my decision.")
    system = str(messages[0].content) if messages[0].type == "system" else ""
    user = _prompt_with_results(messages, turns)
    number = f"{len(turns)}"
    if any(_needs_decision(result, hand_in, turns) for result in last_results):
        decision = invoke_demo(demo, _DECISION, system, user) or {}
        return _calls(messages, [_call(hand_in, decision, number, 0)])
    step = invoke_demo(demo, _STEP, system, user) or {}
    reads = step.get("tool_calls") or []
    if reads:
        calls = [
            _call(read["tool"], {"key": read.get("key")}, number, place)
            for place, read in enumerate(reads)
        ]
        return _calls(messages, calls)
    return _calls(messages, [_call(hand_in, step.get("answer") or {}, number, 0)])


def _prompt_with_results(messages: Sequence[BaseMessage], turns: Sequence[AIMessage]) -> str:
    """The messages of the user, then each result of a read as the scripted assistant reads it."""
    names = {call["id"]: call["name"] for turn in turns for call in turn.tool_calls}
    texts = [str(message.content) for message in messages if message.type == "human"]
    texts.extend(
        _RESULT.format(tool=names.get(message.tool_call_id, ""), content=message.content)
        for message in messages
        if isinstance(message, ToolMessage)
    )
    return "\n".join(texts)


def _refused(result: ToolMessage, hand_in: str, turns: Sequence[AIMessage]) -> str | None:
    """The code of the error of a call, `None` for a hand-in that was taken, and an empty text for
    any other call that worked."""
    if result.status == "error":
        return str(json.loads(str(result.content))["error"]["code"])
    return None if _name_of(result, turns) == hand_in else ""


def _needs_decision(result: ToolMessage, hand_in: str, turns: Sequence[AIMessage]) -> bool:
    """Whether the result asks for the decision alone: the reads are used up, or the decision that
    was handed in had no words."""
    code = _refused(result, hand_in, turns)
    return code == ToolErrorCode.LIMIT_REACHED or (
        bool(code) and _name_of(result, turns) == hand_in
    )


def _name_of(result: ToolMessage, turns: Sequence[AIMessage]) -> str:
    names = {call["id"]: call["name"] for turn in turns for call in turn.tool_calls}
    return names.get(result.tool_call_id, "")


def _call(name: str, args: dict[str, Any], number: str, place: int) -> ToolCall:
    return {"name": name, "args": args, "id": f"call_{number}_{place}", "type": "tool_call"}


def _calls(messages: Sequence[BaseMessage], calls: list[ToolCall]) -> AIMessage:
    return AIMessage(content="", tool_calls=calls, usage_metadata=usage(messages, calls))
