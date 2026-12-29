"""What a walk of a run needs of the directives of the runs: which step received each directive."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID


class RunDirectiveSink(Protocol):
    """The directives of the runs, read and written in the transaction of a walk.

    Part of the run state store; the package docstring lists its ports.
    """

    def mark_received(self, directive_ids: Sequence[str], step_id: UUID | None) -> None:
        """Record that the step received the directives, so that no later step of its node
        receives them as new; a directive that a step received already keeps that step."""
        ...
