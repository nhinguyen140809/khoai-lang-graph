"""What a step returned when it ran before from the same state and succeeded: a walk that runs the
step again hands that back instead of running its node, so that nothing is written twice."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping


@dataclass(frozen=True)
class StepReplay:
    """An element of the context of a walk: `saved_update` gives the update that the step which
    begins returned when it succeeded before, or None when the step runs for the first time."""

    saved_update: Callable[[], Mapping[str, object] | None]
