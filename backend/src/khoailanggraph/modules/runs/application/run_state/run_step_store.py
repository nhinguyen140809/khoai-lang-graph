"""What a walk of a run needs of the steps of the runs: to add a step, keep what it changed, find
the steps that a walk goes on from, and keep the workflow state that a step ended with. A walk works
in the one synchronous transaction it holds, so every method reads and writes in it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from khoailanggraph.modules.runs.domain.run_step import RunStep
    from khoailanggraph.shared.kernel.aggregate_ids import RunId


class RunStepStore(Protocol):
    """The steps of the runs, read and changed in the transaction of a walk.

    Part of the run state store; the package docstring lists its ports.
    """

    def add(self, step: RunStep) -> None:
        """Keep a step that begins."""
        ...

    def by_id(self, step_id: UUID) -> RunStep | None:
        """The step with this id; None when there is none."""
        ...

    def save(self, step: RunStep) -> None:
        """Keep what changed of the step."""
        ...

    def running_steps_of_run(self, run_id: RunId) -> list[RunStep]:
        """The steps of the run that have not ended."""
        ...

    def steps_of_run(self, run_id: RunId) -> list[RunStep]:
        """Every step of the run, the first one first."""
        ...

    def last_step_after(self, run_id: RunId, sequence: int) -> RunStep | None:
        """The last step of the run that comes after the step numbered `sequence`; None when no
        step does. A `sequence` of 0 counts from the first step."""
        ...

    def last_step_with_state(self, run_id: RunId, *, before: int | None = None) -> RunStep | None:
        """The last step of the run that kept a workflow state, among the steps numbered below
        `before`, or among all the steps without it; None when no such step kept one."""
        ...

    def step_ids_from(self, run_id: RunId, sequence: int) -> set[UUID]:
        """The steps of the run numbered `sequence` and after."""
        ...

    def keep_state(
        self,
        step_id: UUID,
        state: Mapping[str, object] | None,
        update: Mapping[str, object] | None = None,
    ) -> None:
        """Keep the workflow state that the step ended with and, when it is given, the update of
        the state that the step returned when it succeeded, in the transaction that saves what it
        wrote. A state of None forgets both. A value that JSON cannot hold, such as an id or a
        time, is kept as its text."""
        ...

    def state_of(self, step_id: UUID) -> dict[str, object] | None:
        """The workflow state that the step kept; None when it kept none."""
        ...

    def succeeded_update(self, run_id: RunId, step_seq: int) -> dict[str, object] | None:
        """The update that the step of the run with this key returned when it succeeded; None
        when no step of that key succeeded."""
        ...
