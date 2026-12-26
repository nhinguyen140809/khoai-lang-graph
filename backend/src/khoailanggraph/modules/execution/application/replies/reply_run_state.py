"""The parts of the run of a reply that change together: the run, its working step, its events and
its costs, read and written in one synchronous unit of the run state."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.runs import NewRun, Run, RunStep
from khoailanggraph.modules.usage import CostEntry, CostSource, UsageTotals
from khoailanggraph.modules.workflow import ASSISTANCE, StepStatus
from khoailanggraph.shared.kernel.run_event_type import RunEventType
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.types.errors import ErrorCode
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from uuid import UUID

    from khoailanggraph.modules.runs import RunEventLog, RunStepStore, RunStore
    from khoailanggraph.modules.usage import SyncCostLedger
    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.types.clock import Clock
    from khoailanggraph.shared.types.id_source import IdSource


@dataclass(frozen=True)
class RunStateStores:
    """The parts of the run state store that the run of a reply writes together, in one synchronous
    unit, with the clock and the ids of what it adds."""

    runs: RunStore
    steps: RunStepStore
    events: RunEventLog
    costs: SyncCostLedger
    clock: Clock
    new_id: IdSource


class RunStateUnit(Protocol):
    """Runs a synchronous change of the run state inside the transaction of the caller."""

    async def write[T](self, work: Callable[[RunStateStores], T]) -> T:
        """Run `work` over the stores of the run state and return what it returns."""
        ...


# The only node of the workflow: the definition names it and its stage, and the step is theirs.
NODE = ASSISTANCE.agent_node


class _Recording:
    """The run of a reply and the step that the assistant works in."""

    def __init__(self, stores: RunStateStores) -> None:
        self.stores = stores
        self.step: RunStep | None = None

    def read(self, run_id: RunId) -> Run | None:
        """The run as it is stored now, and its last step, which the assistant works in."""
        run = self.stores.runs.current(run_id)
        if run is not None:
            self.step = self.stores.steps.last_step_after(run_id, 0)
        return run

    def tell(
        self, run: Run, kind: RunEventType, data: Mapping[str, object], step_id: UUID | None = None
    ) -> None:
        """Add the next event of the run, about one of its steps or about the run itself."""
        sequence = self.stores.events.append(run.id, kind, data, step_id)
        run.note_last_event(sequence, self.stores.clock())

    def begin_step(self, run: Run) -> None:
        """Add the next step of the run, which is the assistant at work."""
        stage = ASSISTANCE.agent_stage
        step = RunStep.begin(
            step_id=self.stores.new_id(),
            run_id=run.id,
            sequence=run.begin_step(stage),
            node=NODE,
            agent_role=ASSISTANCE.agent_role,
            stage=stage,
            iteration=0,
            subject_item_id=None,
            now=self.stores.clock(),
        )
        self.stores.steps.add(step)
        self.step = step
        data = {"node": NODE, "step_id": str(step.id), "agent_role": NODE, "stage": stage}
        self.tell(run, RunEventType.NODE_START, data, step.id)

    def keep(self, run: Run) -> None:
        """Write what changed of the run and of its working step."""
        self.stores.runs.save(run)
        if self.step is not None:
            self.stores.steps.save(self.step)


def start_run(stores: RunStateStores, new_run: NewRun) -> Run:
    """Start the run of a reply with the step of the assistant at work."""
    recording = _Recording(stores)
    run = stores.runs.start(new_run)
    run.begin_walk(stores.clock())
    recording.begin_step(run)
    recording.keep(run)
    return run


def begin_step_again(stores: RunStateStores, run_id: RunId, reason: str) -> UUID | None:
    """Undo the step that was lost and begin the next one: the id of the lost step, or None."""
    recording = _Recording(stores)
    run = recording.read(run_id)
    if run is None:
        return None
    lost = recording.step
    if lost is not None:
        lost.undo(stores.clock(), reason)
        stores.steps.save(lost)
        data = {"node": NODE, "step_id": str(lost.id), "status": lost.status}
        recording.tell(run, RunEventType.NODE_END, data, lost.id)
    recording.begin_step(run)
    recording.keep(run)
    return None if lost is None else lost.id


def record_step_cost(
    stores: RunStateStores, run_id: RunId, model_id: str, usage: UsageTotals
) -> None:
    """Keep the model of the working step, and in the ledger what it cost since the last entry."""
    recording = _Recording(stores)
    run = recording.read(run_id)
    step = recording.step
    if run is None or step is None:
        return
    step.record_calls(model_id or None, step.llm_calls)
    stores.steps.save(step)
    ledger = stores.costs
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
                occurred_at=stores.clock(),
            )
        )


def add_note(stores: RunStateStores, run_id: RunId, note: Mapping[str, str]) -> None:
    """Add a note to the working step, with the event that a stream of the run sends for it."""
    recording = _Recording(stores)
    run = recording.read(run_id)
    step = recording.step
    if run is None or step is None:
        return
    notes = [*step.notes, note]
    step.keep_notes(notes)
    step.record_calls(step.model_id, len(notes))
    recording.tell(run, RunEventType.STEP_NOTE, {"step_id": str(step.id), **note}, step.id)
    recording.keep(run)


def working_step_id(stores: RunStateStores, run_id: RunId) -> UUID | None:
    """The id of the step that the assistant works in, if the run has one."""
    step = stores.steps.last_step_after(run_id, 0)
    return None if step is None else step.id


def finish_run(stores: RunStateStores, run_id: RunId, calls: int) -> None:
    """End the working step and the run as succeeded, with the count of the calls of the step."""
    recording = _Recording(stores)
    run = recording.read(run_id)
    if run is None:
        return
    now = stores.clock()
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


def fail_run(stores: RunStateStores, run_id: RunId, reason: str) -> None:
    """End the run as failed, and its step when it still runs."""
    recording = _Recording(stores)
    run = recording.read(run_id)
    if run is None:
        return
    now = stores.clock()
    step = recording.step
    if step is not None and step.is_running:
        step.fail(now, reason, ())
    run.fail(now, ErrorCode.ASSISTANT_FAILED, reason)
    recording.tell(run, RunEventType.DONE, {"status": RunStatus.FAILED})
    recording.keep(run)


def discard_run(stores: RunStateStores, run_id: RunId) -> None:
    """Remove the run of a reply."""
    stores.runs.discard(run_id)
