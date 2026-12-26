"""A run of a workflow in a thread, and the moves between the states of its life."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.shared.types.errors import invalid_state
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.modules.workflow import StageName
    from khoailanggraph.shared.types.aggregate_ids import ProjectId, RunId, ThreadId, UserId
    from khoailanggraph.shared.types.errors import ErrorCode

# A run that has not ended: a thread has at most one such run of each workflow.
UNFINISHED_RUN_STATUSES = frozenset({RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.INTERRUPTED})
# A run that has ended and never changes again.
FINISHED_RUN_STATUSES = frozenset(RunStatus) - UNFINISHED_RUN_STATUSES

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
    no usage yet. A retry names the step it starts from; `chosen_settings` is what the sender chose
    for the run, kept so that a later retry repeats the choices only."""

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
    chosen_settings: Mapping[str, object]


@dataclass(slots=True, kw_only=True)
class Run:
    """A run of a workflow in a thread: its number in the thread, the version of the workflow it
    froze, where it stands, and what it was started with.

    Its lifecycle follows `RUN_TRANSITIONS`: a move that the status of the run does not allow
    raises `invalid_state`, and a finished run never changes again. `config`, `usage` and
    `run_input` are the JSON objects that the run keeps, read only."""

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
    usage: Mapping[str, object]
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

    def cancel(self, now: datetime) -> None:
        """Stop the run that has not ended; a finished run raises `invalid_state`."""
        self._move_to(RunStatus.CANCELLED)
        self.finished_at = now

    def resume(self) -> None:
        """Let the run that waits for a review go on; any other run raises `invalid_state`."""
        if not self.waits_for_review:
            raise invalid_state(messages.RUN_NOT_IN_REVIEW)
        self._move_to(RunStatus.RUNNING)

    def _move_to(self, status: RunStatus) -> None:
        if status not in RUN_TRANSITIONS[self.status]:
            raise invalid_state(messages.RUN_ALREADY_FINISHED.format(status=self.status))
        self.status = status
