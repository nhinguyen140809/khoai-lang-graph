"""The loop in which a model calls tools until it is done, run by the agent of LangChain.

The loop knows neither what the tools do nor what the model is asked for. The caller gives the
model client, the tools, the limits and every word that the model reads from the loop. The
middleware of this package adds what the agent of LangChain does not do on its own: the calls of a
turn run in the order that their writes need, an error of the model goes back to it as the result
of its call so that it can correct it, the work is handed in with a tool that ends the loop, and
the loop keeps to its limits. Any other error ends the loop and reaches the caller.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import structlog
from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, InputAgentState
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from khoailanggraph.shared.agents.client_chat_model import ClientChatModel
from khoailanggraph.shared.agents.library_messages import app_messages, library_messages
from khoailanggraph.shared.agents.loop_state import (
    LoopMiddleware,
    LoopState,
    StopReason,
    calls_made,
    turns_of,
)
from khoailanggraph.shared.agents.middleware.call_order import TurnCalls, WrittenOrder
from khoailanggraph.shared.agents.middleware.hand_in import HandIn
from khoailanggraph.shared.agents.middleware.limits import AgentLimits
from khoailanggraph.shared.agents.middleware.tool_checks import ToolCallChecks
from khoailanggraph.shared.agents.tools import tools_by_name

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from khoailanggraph.shared.agents.chat_messages import ChatMessage
    from khoailanggraph.shared.agents.middleware.loop_context import LoopContext
    from khoailanggraph.shared.agents.model_client import ModelClient
    from khoailanggraph.shared.agents.tools import AgentTool
    from khoailanggraph.shared.types.validation_issue import ValidationIssue

logger = structlog.get_logger(__name__)

NO_HAND_IN_WORDS = "a loop with a tool that ends it needs the words of a refused hand-in"
# The name of the graph of the agent, in the traces.
AGENT_NAME = "agent_loop"
# The nodes of a turn besides those of the middleware: the model and the tools.
NODES_PER_TURN = 2


@dataclass(frozen=True)
class LoopLimits:
    """How long a loop may go on. `max_tool_calls` counts the calls that ran and worked, without
    those of a tool that ends the loop."""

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


@dataclass(frozen=True)
class LoopOutcome:
    """How a loop ended, and what the model handed in when it finished. `answer` is the text of
    the last message when the model answered without calling a tool; `messages` is the whole
    conversation."""

    reason: StopReason
    turns: int
    tool_calls: int
    handed_in: BaseModel | None = None
    answer: str | None = None
    messages: tuple[ChatMessage, ...] = ()


class AgentLoop:
    """Asks the model, runs the tools it calls and gives it their results, within the limits."""

    def __init__(
        self,
        client: ModelClient,
        tools: Sequence[AgentTool],
        limits: LoopLimits,
        words: LoopWords,
        *,
        context: LoopContext | None = None,
    ) -> None:
        """`context` keeps the conversation within its size; without it, the loop keeps all of
        it."""
        self._tools = tools_by_name(tools)
        if any(tool.ends_loop for tool in tools) and words.hand_in is None:
            raise ValueError(NO_HAND_IN_WORDS)
        self._model = ClientChatModel(client)
        self._limits = limits
        self._words = words
        self._context = context

    def run(self, messages: Sequence[ChatMessage]) -> LoopOutcome:
        """Go on from `messages` until the model is done or a limit is reached."""
        middleware = self._middleware()
        agent = create_agent(
            self._model,
            list(self._tools.values()),
            middleware=middleware,
            state_schema=LoopState,
            name=AGENT_NAME,
        )
        state = agent.invoke(
            InputAgentState(messages=[*library_messages(messages)]),
            RunnableConfig(recursion_limit=_recursion_limit(self._limits.max_turns, middleware)),
        )
        outcome = self._outcome_of(state)
        logger.info(
            "agent loop ended",
            reason=outcome.reason,
            turns=outcome.turns,
            tool_calls=outcome.tool_calls,
        )
        return outcome

    def _middleware(self) -> list[LoopMiddleware]:
        """The middleware of one run, outermost first: the size of the conversation, the order of
        the calls of a turn, the hand-in, the checks of each call, then the limits."""
        words, limits, calls = self._words, self._limits, TurnCalls()
        middleware: list[LoopMiddleware] = [] if self._context is None else [self._context]
        middleware.append(WrittenOrder(self._tools, calls))
        if words.hand_in is not None:
            hand_in = words.hand_in
            middleware.append(HandIn(self._tools, calls, hand_in.after_errors, hand_in.again))
        checks = ToolCallChecks(self._tools, words.refused, words.unknown_tool)
        bounds = AgentLimits(
            self._tools,
            limits.max_turns,
            limits.max_tool_calls,
            words.no_calls_left,
            words.last_turn,
        )
        return [*middleware, checks, bounds]

    def _outcome_of(self, state: dict[str, object]) -> LoopOutcome:
        messages = state.get("messages")
        conversation = list(messages) if isinstance(messages, list) else []
        hand_ins = {name for name, tool in self._tools.items() if tool.ends_loop}
        turns, calls = turns_of(conversation), calls_made(conversation, hand_ins)
        kept = tuple(app_messages(conversation))
        handed_in = state.get("handed_in")
        if isinstance(handed_in, BaseModel):
            return LoopOutcome(StopReason.FINISHED, turns, calls, handed_in, messages=kept)
        reason = state.get("stop_reason")
        if isinstance(reason, StopReason):
            return LoopOutcome(reason, turns, calls, messages=kept)
        last = conversation[-1] if conversation else None
        answer = last.text if isinstance(last, AIMessage) else None
        return LoopOutcome(StopReason.ANSWERED, turns, calls, answer=answer, messages=kept)


def _recursion_limit(max_turns: int, middleware: Sequence[LoopMiddleware]) -> int:
    """The steps that the graph of the agent may take: the nodes of each turn, and of one more
    turn in which a limit ends the loop."""
    hooks = sum(
        _overrides(item, "before_model") + _overrides(item, "after_model") for item in middleware
    )
    return (max_turns + 1) * (NODES_PER_TURN + hooks)


def _overrides(item: LoopMiddleware, hook: str) -> int:
    return int(getattr(type(item), hook) is not getattr(AgentMiddleware, hook))
