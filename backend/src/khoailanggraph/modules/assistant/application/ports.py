"""What the assistant reads from outside while it answers one message, through one session that
the caller holds."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.assistant.application.answers import (
        AssistantDecision,
        ToolCall,
        UiCommand,
    )
    from khoailanggraph.modules.assistant.application.read_log import ReadLog
    from khoailanggraph.shared.types.agent_role import AgentRole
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

    async def kept_commands(self, decision: AssistantDecision) -> list[UiCommand]:
        """The commands of the answer that the client may run in this project."""
        ...
