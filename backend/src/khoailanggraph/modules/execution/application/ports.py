"""What the walk of a run needs from outside: the transaction it commits, the journal that tells of
its work, the trace of its steps, the stores that keep what a step produced, and the rewind of a
run to before one of its steps."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from uuid import UUID

    from khoailanggraph.modules.artifacts.domain.change_set import ChangeSet
    from khoailanggraph.modules.runs import Run, RunStep
    from khoailanggraph.modules.workflow import ItemRef, StepResult
    from khoailanggraph.shared.types.agent_role import AgentRole
    from khoailanggraph.shared.types.aggregate_ids import ProjectId, UserId
    from khoailanggraph.shared.types.run_event_type import RunEventType


class WalkTransaction(Protocol):
    """The one transaction of a walk, which every store of the walk writes in."""

    def commit(self) -> None:
        """Commit what the walk wrote until now."""
        ...


class RunJournal(Protocol):
    """What a run tells of its work: its events, and the notes of its steps."""

    # The step of the run that is writing; None between two steps.
    step: RunStep | None
    # The user whose decision the writes follow, such as an approval at a review; None when the
    # writes follow no decision.
    user_id: UserId | None

    @property
    def step_id(self) -> UUID | None:
        """The step of the run that is writing; None between two steps."""
        ...

    def begin_node(self, step: RunStep, agent_role: AgentRole | None) -> None:
        """A node starts in a step: its writes are credited to the step and to its role."""
        ...

    def add_notes(self, notes: Sequence[Mapping[str, str]]) -> None:
        """The notes of the running step, kept with it and sent as they are written."""
        ...

    def tell(self, event: RunEventType, data: dict[str, object]) -> None:
        """Add an event of the running step."""
        ...

    def emit(
        self, event_type: RunEventType, data: dict[str, object], *, step_id: UUID | None = None
    ) -> int:
        """Add an event of a step, or without one of the whole run, and return its sequence."""
        ...

    def produced(self) -> list[ItemRef]:
        """The items that the node wrote since it began."""
        ...


class WalkTrace(Protocol):
    """The trace of one walk of a run, one span for each of its steps."""

    def begin_step(self, step: RunStep) -> None:
        """A step starts; the calls it makes are inside its span."""
        ...

    def end_step(self, error: str | None = None) -> None:
        """The step ended, with the error it failed with if any."""
        ...


class StepResultStore(Protocol):
    """Where the results of a step that succeeded are kept."""

    def save(self, results: Sequence[StepResult]) -> None:
        """Save what the step wrote, post its reports, and record that it received its
        directives, so that no later step of its node receives them as new."""
        ...


class ChangeSetStore(Protocol):
    """Where the changes that a walk makes outside a step, such as an approval at a review, are
    saved."""

    def save(self, changes: ChangeSet) -> None:
        """Save the changes, credited as the journal of the walk says."""
        ...


class RunRewind(Protocol):
    """The undo of what a run did from one of its steps on."""

    def undo_lost_step(self, run: Run, review_step_id: UUID | None) -> RunStep | None:
        """Undo the last step that a stopped process began in this part of the run, and return
        it; None when no step began yet. A part starts with the run, or with the answer to the
        review that the step `review_step_id` asked."""
        ...

    def bring_back_before(self, step: RunStep, project_id: ProjectId, by_user: UserId) -> None:
        """Set the documents of the project back to how they were before `step` ran, as the user
        asked."""
        ...
