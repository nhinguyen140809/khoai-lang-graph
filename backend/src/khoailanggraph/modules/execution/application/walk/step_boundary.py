"""What the walk does around the node of each step, which the adapter of the graph calls: a step
that already succeeded from the same state gives back what it returned then, and a step that runs
is saved before the graph keeps the state after it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from khoailanggraph.modules.workflow import REState, REStateUpdate


@dataclass(frozen=True)
class StepBoundary:
    """An element of the context of a walk.

    `saved_update` gives the update that the step which begins returned when it succeeded before,
    or None when it runs for the first time; its node then does not run again. `record` saves the
    step that the node ran, from the state it began with and the update it returned, in the
    transaction of the step: a walk that stops after it finds the step done.
    """

    saved_update: Callable[[], Mapping[str, object] | None]
    record: Callable[[REState, REStateUpdate], None]
