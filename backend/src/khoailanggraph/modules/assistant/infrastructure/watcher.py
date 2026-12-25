"""What follows the assistant while it works on a message."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from khoailanggraph.modules.model_access import Usage
    from khoailanggraph.modules.threads.infrastructure.tables import MessageRow


class Watcher(Protocol):
    """What the assistant tells, and asks, of the run that it works in while it works."""

    async def called(self, tool: str, subject: str | None) -> None:
        """A tool was called, on what `subject` names: the run shows it at once."""

    async def arrived(self) -> list[MessageRow]:
        """The messages that came into the run since the last time, now taken in."""

    async def spent(self, model_id: str, usage: Usage) -> None:
        """A call to the model ended: what the calls have used until now."""
