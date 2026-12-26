"""What a walk of a run needs of the directives of the runs: what the workflow issues and reads
through its sink, and which step received each directive."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.workflow import DirectiveSink

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from khoailanggraph.modules.workflow import (
        DirectiveItem,
        DirectiveKind,
        DirectiveSource,
        NodeId,
    )


class RunDirectiveSink(DirectiveSink, Protocol):
    """The directives of the runs, read and written in the transaction of a walk.

    Part of the run state store; the package docstring lists its ports.
    """

    def create_directive(  # noqa: PLR0913 - the fields of a directive
        self,
        run_id: str,
        kind: DirectiveKind,
        *,
        target_node: NodeId,
        source: DirectiveSource,
        iteration: int,
        instruction: str,
        items: list[DirectiveItem],
        decision_id: UUID | None = None,
    ) -> str:
        """Record one directive, issued by a step or by the answer `decision_id` of a user to a
        review, and return its id."""
        ...

    def mark_received(self, directive_ids: Sequence[str], step_id: UUID | None) -> None:
        """Record that the step received the directives, so that no later step of its node
        receives them as new; a directive that a step received already keeps that step."""
        ...
