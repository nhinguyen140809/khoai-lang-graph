"""The loop in which a model calls tools until it is done.

The loop knows neither what the tools do nor what the model is asked for. The caller gives the
call of the model, the tools, the limits and every word that the model reads from the loop. An
error of the model goes back to it as the result of its call, so that it can correct it; any other
error ends the loop and reaches the caller.

The result of a failed call is `{"error": {"code": ..., "message": ..., "hint": ...}}`, the code
one of `ToolErrorCode`, so that the model and the trace tell the kinds of failure apart.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import partial
from typing import TYPE_CHECKING, Protocol

import structlog
from pydantic import BaseModel, ValidationError

from khoailanggraph.shared.agents.chat_messages import (
    AssistantMessage,
    ChatMessage,
    ToolCall,
    ToolResult,
    UserMessage,
)
from khoailanggraph.shared.agents.validation_issues import issues_of
from khoailanggraph.shared.observability.genai import tool_call
from khoailanggraph.shared.types.validation_issue import ValidationIssue

if TYPE_CHECKING:
    from collections.abc import Mapping

logger = structlog.get_logger(__name__)

NO_HAND_IN_WORDS = "a loop with a tool that ends it needs the words of a refused hand-in"

# Asks the model, which may call the tools, for the next message of the conversation.
type Chat = Callable[[list[ChatMessage]], AssistantMessage]


class ToolErrorCode(StrEnum):
    """Why a call of a tool failed, as the model reads it."""

    # The arguments break the schema, are no JSON, or hold a value that the tool refuses.
    INVALID_ARGUMENT = "invalid_argument"
    # No tool, key or id of the name that the call gives.
    NOT_FOUND = "not_found"
    # The call reaches beyond what the role may do.
    NOT_ALLOWED = "not_allowed"
    # What the call changes was changed since it was read.
    CONFLICT = "conflict"
    # The call breaks a rule: of the entries, or of the loop, such as handing in the work twice.
    RULE_VIOLATION = "rule_violation"
    # The calls that the loop allows are used.
    LIMIT_REACHED = "limit_reached"
    # A service that the tool needs failed for a while.
    UNAVAILABLE = "unavailable"


class ToolError(Exception):
    """A tool could not do what the model asked: why, and what to do about it, for the model."""

    def __init__(self, code: ToolErrorCode, message: str, hint: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint


@dataclass(frozen=True)
class PreparedCall:
    """A call whose arguments follow the schema, ready to run."""

    args: BaseModel
    run: Callable[[], str]


class LoopTool(Protocol):
    """What the loop needs of a tool, whatever its arguments are."""

    @property
    def name(self) -> str:
        """The name that the model calls."""
        ...

    @property
    def ends_loop(self) -> bool:
        """Whether the loop is over once the tool accepts a call."""
        ...

    def prepare(self, args: Mapping[str, object]) -> PreparedCall:
        """Check the arguments. Raises a `ValidationError` when they break the schema."""
        ...


@dataclass(frozen=True)
class Tool[ArgsT: BaseModel](LoopTool):
    """Something the model may call: the schema of its arguments, whose name is the name of the
    tool, and what to run with them. `run` returns what the model reads.

    A tool that ends the loop is how the model hands in its work: it runs after the other calls of
    the same message, and the loop goes on when it raises a `ToolError`."""

    args: type[ArgsT]
    run: Callable[[ArgsT], str]
    ends_loop: bool = False

    @property
    def name(self) -> str:
        """The name that the model calls."""
        return self.args.__name__

    def prepare(self, args: Mapping[str, object]) -> PreparedCall:
        """Check the arguments. Raises a `ValidationError` when they break the schema."""
        checked = self.args.model_validate(args)
        return PreparedCall(checked, partial(self.run, checked))


@dataclass(frozen=True)
class LoopLimits:
    """How long a loop may go on. `max_tool_calls` counts the calls that ran, without those that
    were refused and those of a tool that ends the loop."""

    max_turns: int
    max_tool_calls: int


@dataclass(frozen=True)
class HandInWords:
    """What the model reads when its work is not taken, for a loop with a tool that ends it."""

    # Another call of the same message failed: the model reads that error first.
    after_errors: str
    # The work was already handed in by an earlier call of the same message.
    again: str


@dataclass(frozen=True)
class LoopWords:
    """What the model reads from the loop itself."""

    # The arguments of a call do not follow the schema.
    refused: Callable[[Sequence[ValidationIssue]], str]
    # There is no tool of the name that was called; given the names there are.
    unknown_tool: Callable[[Sequence[str]], str]
    # The limit of calls is reached.
    no_calls_left: str
    # Said before the last turn; left out, the model is not told.
    last_turn: str | None = None
    # Required when a tool ends the loop.
    hand_in: HandInWords | None = None


class StopReason(StrEnum):
    """Why a loop ended."""

    # The model answered without calling a tool.
    ANSWERED = "answered"
    # A tool that ends the loop accepted the work.
    FINISHED = "finished"
    MAX_TURNS = "max_turns"
    MAX_TOOL_CALLS = "max_tool_calls"


@dataclass(frozen=True)
class LoopOutcome:
    """How a loop ended, and what the model handed in when it finished. `answer` is the text of
    the last message when the model answered without calling a tool."""

    reason: StopReason
    turns: int
    tool_calls: int
    handed_in: BaseModel | None = None
    answer: str | None = None


class AgentLoop:
    """Asks the model, runs the tools it calls and gives it their results, within the limits."""

    def __init__(
        self, chat: Chat, tools: Sequence[LoopTool], limits: LoopLimits, words: LoopWords
    ) -> None:
        self._chat = chat
        self._tools = {tool.name: tool for tool in tools}
        if len(self._tools) != len(tools):
            msg = "two tools have the same name"
            raise ValueError(msg)
        self._can_hand_in = any(tool.ends_loop for tool in tools)
        if self._can_hand_in and words.hand_in is None:
            raise ValueError(NO_HAND_IN_WORDS)
        self._limits = limits
        self._words = words

    def run(self, messages: list[ChatMessage]) -> LoopOutcome:
        """Go on from `messages`, to which the calls of the model and their results are added."""
        outcome = self._run(messages)
        logger.info(
            "agent loop ended",
            reason=outcome.reason,
            turns=outcome.turns,
            tool_calls=outcome.tool_calls,
        )
        return outcome

    def _run(self, messages: list[ChatMessage]) -> LoopOutcome:
        calls_made = 0
        for turn in range(1, self._limits.max_turns + 1):
            if turn == self._limits.max_turns and self._words.last_turn is not None:
                messages.append(UserMessage(self._words.last_turn))
            reply = self._chat(messages)
            messages.append(reply)
            if not reply.tool_calls and not reply.unreadable_tool_calls:
                return LoopOutcome(StopReason.ANSWERED, turn, calls_made, answer=reply.text)
            batch = _Batch(self._tools, self._words, self._limits.max_tool_calls - calls_made)
            messages.extend(batch.results_of(reply))
            calls_made += batch.calls_made
            if batch.handed_in is not None:
                return LoopOutcome(StopReason.FINISHED, turn, calls_made, batch.handed_in)
            # Without calls left, the only thing still to do is to hand in the work.
            if calls_made >= self._limits.max_tool_calls and not self._can_hand_in:
                return LoopOutcome(StopReason.MAX_TOOL_CALLS, turn, calls_made)
        return LoopOutcome(StopReason.MAX_TURNS, self._limits.max_turns, calls_made)


class _Batch:
    """Runs the calls of one message, one after another in the order the model wrote them."""

    def __init__(self, tools: Mapping[str, LoopTool], words: LoopWords, calls_left: int) -> None:
        self._tools = tools
        self._words = words
        self._calls_left = calls_left
        self.calls_made = 0
        self.handed_in: BaseModel | None = None
        # A call failed in a way that the model can correct.
        self._has_errors = False

    def results_of(self, reply: AssistantMessage) -> list[ToolResult]:
        """The result of each call; every call has one, since providers refuse a conversation in
        which a call has none."""
        unreadable = [
            self._error(call.id, self._refusal([_unreadable(call.error)])).result
            for call in reply.unreadable_tool_calls
        ]
        in_order = sorted(reply.tool_calls, key=lambda call: self._ends_loop(call.name))
        return [*unreadable, *(self._traced(call) for call in in_order)]

    def _ends_loop(self, name: str) -> bool:
        return name in self._tools and self._tools[name].ends_loop

    def _traced(self, call: ToolCall) -> ToolResult:
        with tool_call(call.name, call.arguments) as traced:
            outcome = self._run(call)
            traced.result(outcome.result.text)
            if outcome.error_code is not None:
                traced.set({"error.type": str(outcome.error_code)})
            return outcome.result

    def _run(self, call: ToolCall) -> _CallOutcome:
        tool = self._tools.get(call.name)
        if tool is None:
            unknown = ToolError(
                ToolErrorCode.NOT_FOUND, self._words.unknown_tool(list(self._tools))
            )
            return self._error(call.id, unknown)
        if tool.ends_loop:
            return self._hand_in(call, tool)
        if self.calls_made >= self._calls_left:
            # Not an error of the call: it would be right with calls left.
            spent = ToolError(ToolErrorCode.LIMIT_REACHED, self._words.no_calls_left)
            return _failed(call.id, spent)
        return self._use(call, tool)

    def _use(self, call: ToolCall, tool: LoopTool) -> _CallOutcome:
        try:
            prepared = tool.prepare(call.arguments)
        except ValidationError as error:
            return self._error(call.id, self._refusal(issues_of(error)))
        self.calls_made += 1
        try:
            return _done(call.id, prepared.run())
        except ToolError as error:
            return self._error(call.id, error)

    def _hand_in(self, call: ToolCall, tool: LoopTool) -> _CallOutcome:
        """The work is taken once, and only when every other call of the message worked."""
        words = self._words.hand_in
        if words is None:
            raise ValueError(NO_HAND_IN_WORDS)
        if self.handed_in is not None:
            return _failed(call.id, ToolError(ToolErrorCode.RULE_VIOLATION, words.again))
        if self._has_errors:
            return _failed(call.id, ToolError(ToolErrorCode.RULE_VIOLATION, words.after_errors))
        try:
            prepared = tool.prepare(call.arguments)
        except ValidationError as error:
            return self._error(call.id, self._refusal(issues_of(error)))
        try:
            text = prepared.run()
        except ToolError as error:
            return self._error(call.id, error)
        self.handed_in = prepared.args
        return _done(call.id, text)

    def _refusal(self, issues: Sequence[ValidationIssue]) -> ToolError:
        return ToolError(ToolErrorCode.INVALID_ARGUMENT, self._words.refused(issues))

    def _error(self, call_id: str, error: ToolError) -> _CallOutcome:
        """A failure that the model can correct in its next calls."""
        self._has_errors = True
        return _failed(call_id, error)


def _unreadable(error: str | None) -> ValidationIssue:
    return ValidationIssue(reason=error or "the arguments are not valid JSON")


@dataclass(frozen=True)
class _CallOutcome:
    """The result of a call for the model, and the code of its failure for the trace."""

    result: ToolResult
    error_code: ToolErrorCode | None = None


def _done(call_id: str, text: str) -> _CallOutcome:
    return _CallOutcome(ToolResult(call_id=call_id, text=text))


def _failed(call_id: str, error: ToolError) -> _CallOutcome:
    """The result of a failed call, and its code for the trace."""
    fields = {"code": error.code, "message": error.message, "hint": error.hint}
    text = json.dumps({"error": {name: value for name, value in fields.items() if value}})
    return _CallOutcome(ToolResult(call_id=call_id, text=text, failed=True), error.code)
