"""What the assistant needs from outside: the reads it answers one message with, and the run that
keeps a reply. Both work in the transaction that the caller holds."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.assistant.application.answers import (
        ToolCall,
    )
    from khoailanggraph.modules.assistant.application.read_log import ReadLog
    from khoailanggraph.modules.assistant.application.reply_outcome import AssistantOutcome
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.runs import Run
    from khoailanggraph.modules.threads import ThreadMessage, ThreadSnapshot
    from khoailanggraph.modules.usage import UsageTotals
    from khoailanggraph.shared.types.agent_role import AgentRole
    from khoailanggraph.shared.types.aggregate_ids import ArtifactId, ItemId, ProjectId, UserId
    from khoailanggraph.shared.types.model_id import ModelId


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

    async def history(self) -> str:
        """The last messages of the thread, the oldest first."""
        ...

    def tool_catalog(self) -> str:
        """The reads that the model may ask for, one line each, as the model reads them."""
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


class ReplyRecorder(Protocol):
    """The run of the assistance workflow that replies to a message: it starts `running` with the
    one step of the assistant, shows the calls of its tools as they are made, and ends with the
    reply as a message of the run, or is removed when the message belongs to the workflow."""

    async def start(self, user_id: UserId, thread: ThreadSnapshot, message: ThreadMessage) -> Run:
        """Write the run that replies to `message`, which becomes a message of the run.
        `UnfinishedRunExistsError` says that the thread has an unfinished reply already."""
        ...

    async def begin_again(self, run: Run, reason: str) -> None:
        """Reply in a new step: the process that replied stopped in the last one."""
        ...

    async def record_cost(self, run: Run, model_id: str, usage: UsageTotals) -> None:
        """Keep the model of the step, and what its calls cost since the last time: `usage` is what
        the step has cost until now."""
        ...

    async def note_call(self, run: Run, tool: str, subject: str | None) -> None:
        """Show a call of a tool in the run as it starts."""
        ...

    async def take_arrived(self, run: Run, first: ThreadMessage) -> list[ThreadMessage]:
        """The messages that came into the run while it works, taken in by its step now. `first`
        is the message that the run replies to."""
        ...

    async def finish(
        self, thread: ThreadSnapshot, run: Run, outcome: AssistantOutcome
    ) -> ThreadMessage:
        """End the run with its cost and the reply as a message of the run."""
        ...

    async def record_handed_on(
        self,
        user_id: UserId,
        project: ProjectSnapshot,
        thread: ThreadSnapshot,
        outcome: AssistantOutcome,
    ) -> None:
        """Keep the message that the assistant handed on to the workflow, with its kind and
        model."""
        ...

    async def discard(self, run: Run) -> None:
        """Remove the run made for a message that turned out to belong to the workflow."""
        ...

    async def fail(self, run: Run, reason: str) -> None:
        """End the run of a reply that could not be written."""
        ...
