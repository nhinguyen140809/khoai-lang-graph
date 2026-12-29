"""What the assistant needs from outside: the reads it answers one message with, and the run that
keeps a reply. Both work in the transaction that the caller holds."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.assistant.application.answers import ToolArguments, ToolCall
    from khoailanggraph.modules.assistant.application.read_log import ReadLog
    from khoailanggraph.modules.assistant.domain.decisions import DecisionKind, ToolName
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId, ThreadId
    from khoailanggraph.shared.types.model_id import ModelId
    from khoailanggraph.shared.types.user_id import UserId


@dataclass(frozen=True)
class ReadToolSpec:
    """One read that the model may make: its name, what it gives, and the model of the arguments
    that the model sends, each field with what to put in it."""

    name: ToolName
    description: str
    arguments: ToolArguments


@dataclass(frozen=True)
class ThreadHistory:
    """What the assistant reads of the messages before the one it answers: the summary of the older
    ones (empty without one), and the ones after the summary, one line each, oldest first."""

    summary: str
    recent: str


class ReplyContext(Protocol):
    """The project and the thread of a message, the reads that the model may ask for, and the
    checks of the commands of an answer."""

    @property
    def reads(self) -> ReadLog:
        """What the reads have looked at until now."""
        ...

    def role_models(self) -> Mapping[AgentRole, ModelId]:
        """The model of each agent role, read at call time, so that a test or a script that
        replaces the map with scripted models answers here too."""
        ...

    async def project_head(self) -> str:
        """The head of the project: what it is called and where its work stands."""
        ...

    async def history(self) -> ThreadHistory:
        """The messages of the thread before the one that the assistant answers."""
        ...

    def read_tools(self) -> Sequence[ReadToolSpec]:
        """The reads that the model may make, each as the model reads it."""
        ...

    async def run_tool(self, call: ToolCall) -> str:
        """What one read gives the model."""
        ...

    def subject_of(self, call: ToolCall) -> str | None:
        """What the note of a call says it was about: the title of the record that the read looked
        at, or the words of the user for a read that looks for them; never the key of a record."""
        ...

    @property
    def command_targets(self) -> CommandTargets:
        """What a command of the answer may open in the project."""
        ...


class CommandTargets(Protocol):
    """What a command of an answer may open in a project: its live documents and items, and a
    review that waits for the user."""

    async def has_artifact(self, project_id: ProjectId, artifact_id: ArtifactId) -> bool:
        """Whether the document is live and belongs to the project."""
        ...

    async def has_item(self, project_id: ProjectId, item_id: ItemId) -> bool:
        """Whether the item is live and belongs to the project."""
        ...

    async def has_review_waiting(self, project_id: ProjectId) -> bool:
        """Whether a run of the project waits for the answer of the user to a review."""
        ...


class HandedOnLog(Protocol):
    """The messages that the assistant handed on to the workflow: one entry each, with the kind of
    the decision and the model that made it."""

    async def record(
        self,
        user_id: UserId,
        project_id: ProjectId,
        thread_id: ThreadId,
        kind: DecisionKind,
        model_id: str,
    ) -> None:
        """Keep that the assistant handed a message of the thread on to the workflow."""
        ...
