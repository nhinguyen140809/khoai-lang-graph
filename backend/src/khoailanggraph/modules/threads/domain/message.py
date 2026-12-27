"""A message of a thread: who wrote it, what it links to, and what became of a message of the user.

Other modules read a message as a `ThreadMessage` and write one as a `NewMessage`; the threads keep
its place in the thread and its delivery."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, NewType
from uuid import UUID

if TYPE_CHECKING:
    from datetime import datetime

    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, RunId, ThreadId
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind

MessageId = NewType("MessageId", UUID)


class MessageAuthor(StrEnum):
    """Who wrote a message of a thread."""

    USER = "user"
    AGENT = "agent"
    SYSTEM = "system"


class MessageDelivery(StrEnum):
    """What became of a message of the user: it started a run, waits for the open run, was
    read by a step, or the run ended before a step read it."""

    STARTED_RUN = "started_run"
    PENDING = "pending"
    DELIVERED = "delivered"
    UNDELIVERED = "undelivered"


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactLink:
    """A version of an artifact that a message names: what the message was written from or
    wrote."""

    artifact_id: ArtifactId
    kind: ArtifactKind
    title: str
    version: int


@dataclass(frozen=True, slots=True, kw_only=True)
class ItemLink:
    """A version of an item that a message names."""

    item_id: ItemId
    kind: ItemKind
    key: str
    version: int


@dataclass(frozen=True, slots=True, kw_only=True)
class MessageCommand:
    """What a message asks the client to run once, by the key of the command, with the record it
    opens and the phrase that names it."""

    command: str
    artifact_id: str | None = None
    item_id: str | None = None
    label: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class NewMessage:
    """A message to add at the end of a thread. A message of the user has a delivery; the report
    of an agent names the run that wrote it."""

    author: MessageAuthor
    content: str
    run_id: RunId | None = None
    agent_role: AgentRole | None = None
    delivery: MessageDelivery | None = None
    artifact_links: tuple[ArtifactLink, ...] = ()
    item_links: tuple[ItemLink, ...] = ()
    commands: tuple[MessageCommand, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class ThreadMessage:
    """A message of a thread as other modules read it. `sequence` is its place in the thread,
    from 1; `delivered_in_step_id` names the step of a run that read a message of the user."""

    id: MessageId
    thread_id: ThreadId
    sequence: int
    run_id: RunId | None
    author: MessageAuthor
    agent_role: AgentRole | None
    content: str
    delivery: MessageDelivery | None
    delivered_in_step_id: UUID | None
    artifact_links: tuple[ArtifactLink, ...]
    item_links: tuple[ItemLink, ...]
    commands: tuple[MessageCommand, ...]
    created_at: datetime

    def history_line(self) -> str:
        """The message on one line as a model reads the earlier messages: who wrote it, then its
        text with the line breaks and runs of spaces as single spaces."""
        who = (
            MessageAuthor.USER
            if self.author == MessageAuthor.USER
            else f"agent ({self.agent_role or 'workflow'})"
        )
        return f"{who}: {' '.join(self.content.split())}"
