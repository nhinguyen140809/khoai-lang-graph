"""A run of a workflow in a thread, and the moves between the states of its life."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.types.errors import invalid_state

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.modules.runs.domain.run_choices import RunChoices
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, RunId, ThreadId
    from khoailanggraph.shared.kernel.stage_name import StageName
    from khoailanggraph.shared.types.errors import ErrorCode
    from khoailanggraph.shared.types.user_id import UserId

# A run that has not ended: a thread has at most one such run of each workflow.
UNFINISHED_RUN_STATUSES = frozenset({RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.INTERRUPTED})
# A run that has ended and never changes again.
FINISHED_RUN_STATUSES = frozenset(RunStatus) - UNFINISHED_RUN_STATUSES


def takes_waiting_message(
    run_id: RunId, waited_run_id: RunId | None, waited_run_status: RunStatus | None
) -> bool:
    """Whether a run takes a message of the user that waits for the run `waited_run_id`, whose
    status is `waited_run_status` (None when it is gone): a message that waits for this run or for
    no run that is unfinished. A message that waits for another run that is not finished, such as
    a reply of the assistant, stays for that run."""
    return (
        waited_run_id is None
        or waited_run_id == run_id
        or waited_run_status not in UNFINISHED_RUN_STATUSES
    )


# The statuses that a run may move to from each status; a finished run moves to none.
RUN_TRANSITIONS: Mapping[RunStatus, frozenset[RunStatus]] = MappingProxyType(
    {
        RunStatus.QUEUED: frozenset({RunStatus.RUNNING, RunStatus.CANCELLED, RunStatus.FAILED}),
        RunStatus.RUNNING: frozenset(
            {
                RunStatus.INTERRUPTED,
                RunStatus.SUCCEEDED,
                RunStatus.FAILED,
                RunStatus.CANCELLED,
            }
        ),
        RunStatus.INTERRUPTED: frozenset(
            {RunStatus.RUNNING, RunStatus.CANCELLED, RunStatus.FAILED}
        ),
        **{status: frozenset() for status in FINISHED_RUN_STATUSES},
    }
)


@dataclass(frozen=True, slots=True, kw_only=True)
class RunFailure:
    """Why a run failed: the error code, its message and the stage where it happened."""

    code: ErrorCode
    message: str | None
    stage: StageName | None


@dataclass(frozen=True, slots=True, kw_only=True)
class NewRun:
    """What a run that starts now is made of; it is queued, with the next number of its thread and
    no step yet. A retry names the step it starts from; `choices` is what the sender chose for the
    run, kept so that a later retry repeats the choices only."""

    id: RunId
    thread_id: ThreadId
    project_id: ProjectId
    started_by: UserId
    workflow_name: str
    workflow_version: int
    current_stage: StageName
    config: Mapping[str, object]
    retry_of_run_id: RunId | None
    retry_from_step_id: UUID | None
    choices: RunChoices


class UnfinishedRunExistsError(Exception):
    """The thread already has an unfinished run of the workflow, which another request started
    between the moment this one looked and the moment it wrote."""

    def __init__(self, existing: Run) -> None:
        super().__init__("the thread has an unfinished run of this workflow")
        self.existing = existing


@dataclass(slots=True, kw_only=True)
class Run:
    """A run of a workflow in a thread: its number in the thread, the version of the workflow it
    froze, where it stands, and what it was started with.

    Its lifecycle follows `RUN_TRANSITIONS`: a move that the status of the run does not allow
    raises `invalid_state`, and a finished run never changes again. `config` and `run_input`
    are the JSON objects that the run keeps, read only. What the run cost is kept in the ledger of
    the usage, by its steps."""

    id: RunId
    thread_id: ThreadId
    project_id: ProjectId
    number: int
    started_by: UserId
    workflow_name: str
    workflow_version: int
    status: RunStatus
    current_stage: StageName
    iteration_count: int
    config: Mapping[str, object]
    retry_of_run_id: RunId | None
    failure: RunFailure | None
    step_count: int
    last_event_id: int
    run_input: Mapping[str, object]
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @property
    def is_finished(self) -> bool:
        """Whether the run has ended, and so never changes again."""
        return self.status in FINISHED_RUN_STATUSES

    @property
    def waits_for_review(self) -> bool:
        """Whether the run waits at an interrupt for the answer of the user."""
        return self.status is RunStatus.INTERRUPTED

    def begin_walk(self, now: datetime) -> None:
        """A walker takes the run: a queued run starts running; a running run, whose walker
        stopped, goes on. The time it first started stays."""
        if self.status is not RunStatus.RUNNING:
            self._move_to(RunStatus.RUNNING)
        self.started_at = self.started_at or now

    def begin_step(self, stage: StageName) -> int:
        """Count a step that begins at `stage`, and return its number in the run."""
        self._check_not_finished()
        self.step_count += 1
        self.current_stage = stage
        return self.step_count

    def reach(self, stage: StageName, iteration_count: int) -> None:
        """The work of the run is now at `stage`, and the workflow went round its loop
        `iteration_count` times."""
        self._check_not_finished()
        self.current_stage = stage
        self.iteration_count = iteration_count

    def note_last_event(self, event_id: int, now: datetime) -> None:
        """The last event that the run wrote, so a client that reads it knows where its stream
        stands; a finished run notes the events that end it too."""
        self.last_event_id = event_id
        self.updated_at = now

    def pause(self) -> None:
        """The running run waits at a review for the answer of the user."""
        self._move_to(RunStatus.INTERRUPTED)

    def succeed(self, now: datetime) -> None:
        """The running run reached the end of its workflow."""
        self._move_to(RunStatus.SUCCEEDED)
        self.finished_at = now

    def fail(self, now: datetime, code: ErrorCode, message: str | None) -> None:
        """The run ends with an error at the stage where it stands."""
        self._move_to(RunStatus.FAILED)
        self.failure = RunFailure(code=code, message=message, stage=self.current_stage)
        self.finished_at = now

    def cancel(self, now: datetime) -> None:
        """Stop the run that has not ended; a finished run raises `invalid_state`."""
        self._move_to(RunStatus.CANCELLED)
        self.finished_at = now

    def resume(self) -> None:
        """Let the run that waits for a review go on; any other run raises `invalid_state`."""
        if not self.waits_for_review:
            raise invalid_state(messages.RUN_NOT_IN_REVIEW)
        self._move_to(RunStatus.RUNNING)

    def _check_not_finished(self) -> None:
        if self.is_finished:
            raise invalid_state(messages.RUN_ALREADY_FINISHED.format(status=self.status))

    def _move_to(self, status: RunStatus) -> None:
        if status not in RUN_TRANSITIONS[self.status]:
            raise invalid_state(messages.RUN_ALREADY_FINISHED.format(status=self.status))
        self.status = status
