"""A step of a run: one node of the workflow, from the moment it begins to the moment it ends."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.shared.kernel.step_status import StepStatus
from khoailanggraph.shared.types.errors import invalid_state

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.aggregate_ids import ItemId, RunId
    from khoailanggraph.shared.kernel.node_id import NodeId
    from khoailanggraph.shared.kernel.stage_name import StageName
    from khoailanggraph.shared.kernel.step_recap import StepRecap


@dataclass(slots=True, kw_only=True)
class RunStep:
    """A step of a run, numbered from 1 in its run.

    A step runs until it succeeds or fails, and changes no more after that; only `undo`, which
    takes back a step that a stopped process left, changes an ended step. A step that asked the
    user waits for the answer, then runs on as the same step. `notes` and `produced`
    are the JSON values that the step keeps, read only. `recap` is what a step that succeeded did,
    for the steps after it; a step that failed or was taken back has none. What its calls cost is
    kept in the ledger of the usage."""

    id: UUID
    run_id: RunId
    sequence: int
    node: NodeId
    agent_role: AgentRole | None
    stage: StageName
    status: StepStatus
    iteration: int
    subject_item_id: ItemId | None
    model_id: str | None
    llm_calls: int
    notes: tuple[Mapping[str, object], ...]
    produced: tuple[Mapping[str, object], ...]
    error: str | None
    started_at: datetime
    finished_at: datetime | None
    recap: StepRecap | None = None
    # How many steps the state before the step had gone through: with the run, the key that finds
    # the step again when the walk runs it once more from that state. None in a step kept before.
    step_seq: int | None = None

    @classmethod
    def begin(  # noqa: PLR0913 - the fields that a step begins with
        cls,
        *,
        step_id: UUID,
        run_id: RunId,
        sequence: int,
        node: NodeId,
        agent_role: AgentRole | None,
        stage: StageName,
        iteration: int,
        subject_item_id: ItemId | None,
        now: datetime,
        step_seq: int | None = None,
    ) -> RunStep:
        """A step that begins now, with no call, note or output yet."""
        return cls(
            id=step_id,
            run_id=run_id,
            sequence=sequence,
            node=node,
            agent_role=agent_role,
            stage=stage,
            status=StepStatus.RUNNING,
            iteration=iteration,
            subject_item_id=subject_item_id,
            model_id=None,
            llm_calls=0,
            notes=(),
            produced=(),
            error=None,
            started_at=now,
            finished_at=None,
            step_seq=step_seq,
        )

    @property
    def is_running(self) -> bool:
        """Whether the step has not ended yet."""
        return self.status is StepStatus.RUNNING

    @property
    def is_waiting(self) -> bool:
        """Whether the step asked the user and waits for the answer."""
        return self.status is StepStatus.WAITING

    def wait(self) -> None:
        """The node of the step asked the user: the step waits for the answer."""
        self._check_running()
        self.status = StepStatus.WAITING

    def run_on(self) -> None:
        """The user answered what the step asked: the step runs on."""
        if not self.is_waiting:
            raise invalid_state(messages.STEP_NOT_WAITING.format(status=self.status))
        self.status = StepStatus.RUNNING

    def drop_wait(self, now: datetime, reason: str) -> None:
        """The run was cancelled while the step waited for the user: the step ends failed for
        `reason`."""
        if not self.is_waiting:
            raise invalid_state(messages.STEP_NOT_WAITING.format(status=self.status))
        self.status = StepStatus.FAILED
        self.error = reason
        self.finished_at = now

    def record_calls(self, model_id: str | None, calls: int) -> None:
        """The calls of models that the step made so far: their count and the model of the last
        one."""
        self._check_running()
        self.model_id = model_id
        self.llm_calls = calls

    def keep_notes(self, notes: Sequence[Mapping[str, object]]) -> None:
        """The notes that the step has written so far, oldest first."""
        self._check_running()
        self.notes = tuple(MappingProxyType(dict(note)) for note in notes)

    def succeed(
        self,
        now: datetime,
        produced: Sequence[Mapping[str, object]],
        recap: StepRecap | None = None,
    ) -> None:
        """The node of the step ended well, having produced `produced` and done what `recap`
        says."""
        self._end(StepStatus.SUCCEEDED, now, produced)
        self.recap = recap

    def fail(self, now: datetime, error: str, produced: Sequence[Mapping[str, object]]) -> None:
        """The node of the step ended with `error`, having produced `produced`."""
        self._end(StepStatus.FAILED, now, produced)
        self.error = error

    def undo(self, now: datetime, reason: str) -> None:
        """Take back the step that a stopped process left, ended or not: it counts as failed for
        `reason`, so that the walk may run its node again."""
        self.status = StepStatus.FAILED
        self.error = reason
        self.finished_at = now
        self.recap = None

    def _end(
        self, status: StepStatus, now: datetime, produced: Sequence[Mapping[str, object]]
    ) -> None:
        self._check_running()
        self.status = status
        self.finished_at = now
        self.produced = tuple(MappingProxyType(dict(entry)) for entry in produced)

    def _check_running(self) -> None:
        if not self.is_running:
            raise invalid_state(messages.STEP_ALREADY_ENDED.format(status=self.status))
