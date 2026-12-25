"""The shapes of the messages of a thread in the API, and of the answer to a message sent."""

from __future__ import annotations

from pydantic import BaseModel

from khoailanggraph.modules.assistant.infrastructure.schemas import UiCommand
from khoailanggraph.modules.runs.infrastructure.schemas import ArtifactRef, ItemRef, Run
from khoailanggraph.modules.threads import MessageAuthor, MessageDelivery
from khoailanggraph.shared.http.serialization import IsoDatetime
from khoailanggraph.shared.types.agent_role import AgentRole


class Message(BaseModel):  # noqa: D101 - older than the rule
    id: str
    thread_id: str
    sequence: int
    run_id: str | None
    author: MessageAuthor
    agent_role: AgentRole | None
    content: str
    artifact_refs: list[ArtifactRef]
    item_refs: list[ItemRef]
    delivery: MessageDelivery | None
    delivered_in_step_id: str | None
    # What an answer of the assistant asks the client to run once; empty on every other message.
    commands: list[UiCommand] = []
    created_at: IsoDatetime


class SendMessageResponse(BaseModel):
    """The message, and the run that took it: the run of the work of the project, or the run of the
    assistant that is answering the message."""

    message: Message
    run: Run
