"""The tools of the loop of the assistant: one for each read of the project, and the one with which
it hands in its decision.

The loop runs in a worker thread, because the agent of the library runs its middleware only in
order there; the reads run on the event loop of the request, whose session they use. A read waits
for the read before it, so that one session never serves two reads at once.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field, create_model

from khoailanggraph.modules.assistant.application.answers import AssistantDecision, ToolCall
from khoailanggraph.modules.assistant.domain.decisions import DecisionKind
from khoailanggraph.shared.agents.chat_messages import UserMessage
from khoailanggraph.shared.agents.tools import (
    AgentTool,
    ToolError,
    ToolErrorCode,
    read_tool,
    write_tool,
)
from khoailanggraph.shared.files.prompt_files import fill, load_text

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from khoailanggraph.modules.assistant.application.ports import ReadToolSpec, ReplyContext
    from khoailanggraph.modules.assistant.application.watcher import Watcher
    from khoailanggraph.modules.threads import ThreadMessage
    from khoailanggraph.modules.workflow import AnswerLoop
    from khoailanggraph.shared.agents.chat_messages import ChatMessage

# What the model reads when its decision holds no words for the user.
ASK_FOR_WORDS = load_text(__package__, "_empty_answer", 1)
# The tag of a message of the user that came while the assistant worked.
NEW_MESSAGE = "<new_message>\n{content}\n</new_message>"


class _ReadArgs(BaseModel):
    key: str | None = None


@dataclass
class ReplyReads:
    """What the reads of one message share: the context they read with, what follows the reply,
    the event loop of the request, and the messages that came meanwhile."""

    context: ReplyContext
    watcher: Watcher | None
    event_loop: asyncio.AbstractEventLoop
    # Told after each read, so that what the reply has used shows while it works.
    after_read: Callable[[], Awaitable[None]]
    arrivals: list[ThreadMessage] = field(default_factory=list)
    _turn: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def take_arrivals(self, messages: list[ChatMessage]) -> None:
        """Add the messages that came since the last look to what the model reads next."""
        messages.extend(UserMessage(text) for text in await self._arrived_texts())

    async def _arrived_texts(self) -> list[str]:
        if self.watcher is None:
            return []
        arrived = await self.watcher.arrived()
        self.arrivals.extend(arrived)
        return [NEW_MESSAGE.format(content=message.content) for message in arrived]

    async def read(self, call: ToolCall) -> str:
        """What one read gives the model, with the messages that came while it read."""
        async with self._turn:
            reads = self.context.reads
            reads.calls.append((call.tool, call.key))
            reads.subject = None
            result = await self.context.run_tool(call)
            if self.watcher is not None:
                await self.watcher.called(call.tool, self.context.subject_of(call))
            await self.after_read()
            return "\n".join([result, *await self._arrived_texts()])

    def tool_of(self, spec: ReadToolSpec) -> AgentTool:
        """The tool of one read, which the worker thread of the loop calls."""
        args = create_model(
            spec.name.value,
            __base__=_ReadArgs,
            __doc__=spec.description,
            key=(str | None, Field(default=None, description=spec.key_meaning)),
        )

        @read_tool(args)
        def run(call: _ReadArgs) -> str:
            asked = ToolCall(tool=spec.name, key=call.key)
            return asyncio.run_coroutine_threadsafe(self.read(asked), self.event_loop).result()

        return run


def answer_tool(loop: AnswerLoop, offered: list[AssistantDecision]) -> AgentTool:
    """The tool with which the model hands in its decision; one that leaves the user no words is
    refused, so that the model writes them. Each decision offered is kept in `offered`, so that a
    model that never writes the words still has its decision, answered with the words of the app."""

    @write_tool(
        create_model(loop.answer_tool, __base__=AssistantDecision, __doc__=loop.answer_description),
        ends_loop=True,
    )
    def run(decision: AssistantDecision) -> str:
        offered.append(decision)
        if decision.kind != DecisionKind.WORKFLOW and not decision.text.strip():
            words = fill(ASK_FOR_WORDS, {"kind": decision.kind})
            raise ToolError(ToolErrorCode.RULE_VIOLATION, words)
        return loop.handed_in

    return run
