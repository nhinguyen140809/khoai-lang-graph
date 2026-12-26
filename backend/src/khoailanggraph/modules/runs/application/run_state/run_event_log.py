"""What a walk of a run, or the recovery of one, needs of the log of a run: to add the next event
and to know the last one. It works in the synchronous transaction of its caller, which no other
transaction writes the log of the run beside."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.kernel.run_event_type import RunEventType


class RunEventLog(Protocol):
    """The log of the runs, which a stream of a run reads in order.

    Part of the run state store; the package docstring lists its ports.
    """

    def append(
        self,
        run_id: RunId,
        event: RunEventType,
        data: Mapping[str, object],
        step_id: UUID | None = None,
    ) -> int:
        """Add the next event of the run, for a step or for the whole run, and return its
        sequence."""
        ...

    def last_sequence(self, run_id: RunId) -> int:
        """The sequence of the last event of the run; 0 when it has none."""
        ...
