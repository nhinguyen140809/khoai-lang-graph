"""The rows of the run of a reply that change together: the run, its working step and its events,
read and written in one synchronous transaction."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.runs import NewRun, Run, RunStep
from khoailanggraph.modules.runs.adapters import run_event_log, run_step_store, run_store
from khoailanggraph.modules.usage import CostEntry, CostSource, UsageTotals
from khoailanggraph.modules.usage.adapters import sync_cost_ledger
from khoailanggraph.modules.workflow import ASSISTANCE, StepStatus
from khoailanggraph.shared.random_ids import new_id
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.errors import ErrorCode
from khoailanggraph.shared.types.model_id import ModelId
from khoailanggraph.shared.types.run_event_type import RunEventType
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime
    from uuid import UUID

    from sqlalchemy.orm import Session

    from khoailanggraph.shared.types.aggregate_ids import RunId


# The only node of the workflow: the definition names it and its stage, and the step is theirs.
NODE = ASSISTANCE.agent_node


class RunRecording:
    """The run of a reply and the step that the assistant works in, read and changed in one
    synchronous transaction."""

    def __init__(self, sync: Session) -> None:
        self._sync = sync
        self.runs = run_store(sync)
        self.steps = run_step_store(sync)
        self._events = run_event_log(sync)
        self.step: RunStep | None = None

    def read(self, run_id: RunId) -> Run | None:
        """The run as it is stored now, and its last step, which the assistant works in."""
        run = self.runs.current(run_id)
        if run is not None:
            self.step = self.steps.last_step_after(run_id, 0)
        return run

    def tell(
        self, run: Run, kind: RunEventType, data: Mapping[str, object], step_id: UUID | None = None
    ) -> None:
        """Add the next event of the run, about one of its steps or about the run itself."""
        run.note_last_event(self._events.append(run.id, kind, data, step_id), utcnow())

    def begin_step(self, run: Run, now: datetime) -> None:
        """Add the next step of the run, which is the assistant at work."""
        stage = ASSISTANCE.agent_stage
        step = RunStep.begin(
            step_id=new_id(),
            run_id=run.id,
            sequence=run.begin_step(stage),
            node=NODE,
            agent_role=ASSISTANCE.agent_role,
            stage=stage,
            iteration=0,
            subject_item_id=None,
            now=now,
        )
        self.steps.add(step)
        self.step = step
        data = {"node": NODE, "step_id": str(step.id), "agent_role": NODE, "stage": stage}
        self.tell(run, RunEventType.NODE_START, data, step.id)

    def keep(self, run: Run) -> None:
        """Write what changed of the run and of its working step."""
        self.runs.save(run)
        if self.step is not None:
            self.steps.save(self.step)
        self._sync.flush()


def start_run(sync: Session, new_run: NewRun, now: datetime) -> Run:
    """Start the run of a reply with the step of the assistant at work."""
    recording = RunRecording(sync)
    run = recording.runs.start(new_run)
    run.begin_walk(now)
    recording.begin_step(run, now)
    recording.keep(run)
    return run


def begin_step_again(sync: Session, run_id: RunId, reason: str, now: datetime) -> UUID | None:
    """Undo the step that was lost and begin the next one: the id of the lost step, or None."""
    recording = RunRecording(sync)
    run = recording.read(run_id)
    if run is None:
        return None
    lost = recording.step
    if lost is not None:
        lost.undo(now, reason)
        recording.steps.save(lost)
        data = {"node": NODE, "step_id": str(lost.id), "status": lost.status}
        recording.tell(run, RunEventType.NODE_END, data, lost.id)
    recording.begin_step(run, now)
    recording.keep(run)
    return None if lost is None else lost.id


def record_step_cost(sync: Session, run_id: RunId, model_id: str, usage: UsageTotals) -> None:
    """Keep the model of the working step, and in the ledger what it cost since the last entry."""
    recording = RunRecording(sync)
    run = recording.read(run_id)
    step = recording.step
    if run is None or step is None:
        return
    step.record_calls(model_id or None, step.llm_calls)
    recording.steps.save(step)
    ledger = sync_cost_ledger(sync)
    added = usage.minus(ledger.usage_of_sources([step.id]).get(step.id, UsageTotals()))
    if not added.is_zero():
        ledger.record(
            CostEntry(
                user_id=run.started_by,
                project_id=run.project_id,
                source=CostSource.RUN_STEP,
                source_id=step.id,
                agent_role=ASSISTANCE.agent_role,
                model_id=ModelId(model_id) if model_id else None,
                usage=added,
                occurred_at=utcnow(),
            )
        )


def add_note(sync: Session, run_id: RunId, note: Mapping[str, str]) -> None:
    """Add a note to the working step, with the event that a stream of the run sends for it."""
    recording = RunRecording(sync)
    run = recording.read(run_id)
    step = recording.step
    if run is None or step is None:
        return
    notes = [*step.notes, note]
    step.keep_notes(notes)
    step.record_calls(step.model_id, len(notes))
    recording.tell(run, RunEventType.STEP_NOTE, {"step_id": str(step.id), **note}, step.id)
    recording.keep(run)


def working_step_id(sync: Session, run_id: RunId) -> UUID | None:
    """The id of the step that the assistant works in, if the run has one."""
    step = run_step_store(sync).last_step_after(run_id, 0)
    return None if step is None else step.id


def finish_run(sync: Session, run_id: RunId, calls: int, now: datetime) -> None:
    """End the working step and the run as succeeded, with the count of the calls of the step."""
    recording = RunRecording(sync)
    run = recording.read(run_id)
    if run is None:
        return
    step = recording.step
    if step is not None:
        step.record_calls(step.model_id, calls)
        step.succeed(now, ())
    step_id = None if step is None else step.id
    ended = {"node": NODE, "step_id": None if step_id is None else str(step_id)}
    recording.tell(run, RunEventType.NODE_END, {**ended, "status": StepStatus.SUCCEEDED}, step_id)
    recording.tell(run, RunEventType.DONE, {"status": RunStatus.SUCCEEDED})
    run.succeed(now)
    recording.keep(run)


def fail_run(sync: Session, run_id: RunId, reason: str, now: datetime) -> None:
    """End the run as failed, and its step when it still runs."""
    recording = RunRecording(sync)
    run = recording.read(run_id)
    if run is None:
        return
    step = recording.step
    if step is not None and step.is_running:
        step.fail(now, reason, ())
    run.fail(now, ErrorCode.ASSISTANT_FAILED, reason)
    recording.tell(run, RunEventType.DONE, {"status": RunStatus.FAILED})
    recording.keep(run)
