"""One step of a run: what its node is handed, and the result that it gives back.

A node reads the entries of the project as its step leaves them. A node that writes is also given
the changes of its step; a node that only reads is not. Nothing a node writes is saved by the node:
it hands a `StepResult` to whoever runs the steps, which saves the changes and posts the reports
when the step succeeded, and drops both when it failed.
"""

from __future__ import annotations

from functools import wraps
from typing import TYPE_CHECKING, TypedDict

from khoailanggraph.modules.workflow.application.step_result import (
    Note,
    NoteStream,
    StepResult,
)
from khoailanggraph.modules.workflow.domain.run_config import RunConfig
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    run_definition_of,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_access import access_of
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_reader import (
    StagedEntryReader,
)
from khoailanggraph.modules.workflow.requirements_graph.step.decision_ledger import ledger_of
from khoailanggraph.modules.workflow.requirements_graph.step.step_changes import StepChanges
from khoailanggraph.modules.workflow.requirements_graph.step.step_recaps import (
    agent_notes_kept,
    leaves_recap,
    recap_of,
    recaps_for,
)
from khoailanggraph.modules.workflow.requirements_graph.step.task_brief import (
    TaskBrief,
    brief_of,
    recaps_summed_up,
)
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.kernel.step_status import StepStatus
from khoailanggraph.shared.kernel.step_wait import StepWaitsForUser
from khoailanggraph.shared.types.errors import run_code_of

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from khoailanggraph.modules.artifacts.domain.change_sets.change_set import ChangeSet
    from khoailanggraph.modules.workflow.application.ports import EntryReader
    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.application.step_result import ConversationSummary
    from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
        WorkflowDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.state import (
        REState,
        REStateUpdate,
    )
    from khoailanggraph.shared.kernel.node_id import NodeId
    from khoailanggraph.shared.kernel.stage_name import StageName
    from khoailanggraph.shared.kernel.step_recap import AgentNote

# A node as the graph calls it: the state and the context of the run, and the update of the state.
type NodeFunction = Callable[[REState, RunContext], REStateUpdate]


class ReadingStep:
    """What a node that writes no entry is handed: the project and the settings of its run, the
    entries of the project as they are now, and where it tells the user what it did."""

    def __init__(
        self,
        entries: EntryReader,
        stream: NoteStream | None,
        *,
        project_id: str,
        run_config: RunConfig,
    ) -> None:
        self.project_id = project_id
        self.run_config = run_config
        self.entries = entries
        self.notes: list[Note] = []
        self.reports: list[str] = []
        # What the agent of the step wrote for the later steps; never shown to the user.
        self.agent_notes: list[AgentNote] = []
        # The summaries that the step made of the conversations it reads, saved with it.
        self.summaries: list[ConversationSummary] = []
        self._stream = stream

    def add_notes(self, notes: Sequence[Note]) -> None:
        """Short notes to the user, sent at once and kept with the result."""
        self.notes.extend(notes)
        if self._stream is not None:
            self._stream(notes)

    def add_report(self, content: str) -> None:
        """A report of the step to the user, posted once the step has succeeded."""
        self.reports.append(content)


class StepContext(ReadingStep):
    """What a node that writes is handed: also the changes of its step, and its task brief."""

    def __init__(  # noqa: PLR0913 - what a step is handed
        self,
        entries: EntryReader,
        stream: NoteStream | None,
        changes: StepChanges,
        brief: TaskBrief | None = None,
        *,
        project_id: str,
        run_config: RunConfig,
    ) -> None:
        super().__init__(entries, stream, project_id=project_id, run_config=run_config)
        self.changes = changes
        self.brief = brief or TaskBrief()


type WritingNode = Callable[[REState, RunContext, StepContext], REStateUpdate]
type ReadingNode = Callable[[REState, RunContext, ReadingStep], REStateUpdate]


def safe_node(node_id: NodeId) -> Callable[[WritingNode], NodeFunction]:
    """The node `node_id` of the definition, which writes, as the graph calls it: it reads and
    writes the kinds that the definition of its run gives it, and its failures end its step."""

    def step_of(state: REState, context: RunContext, changes: ChangeSet) -> StepContext:
        definition = run_definition_of(context)
        access = access_of(node_id, definition)
        return StepContext(
            StagedEntryReader(changes.entries, access),
            context.note_stream,
            StepChanges(changes, access),
            brief_of(
                node_id,
                state,
                context.directive_sink,
                recaps_for(node_id, context.run_id, context.step_recaps, definition),
                ledger_of(context),
            ),
            **_run_of(state),
        )

    def guard(fn: WritingNode) -> NodeFunction:
        return _guarded(fn, node_id, step_of)

    return guard


def safe_reading_node(node_id: NodeId) -> Callable[[ReadingNode], NodeFunction]:
    """The node `node_id` of the definition, which writes no entry, as the graph calls it: it is
    given no way to write one, and reads the kinds that the definition of its run gives it."""

    def step_of(state: REState, context: RunContext, changes: ChangeSet) -> ReadingStep:
        access = access_of(node_id, run_definition_of(context))
        return ReadingStep(
            StagedEntryReader(changes.entries, access), context.note_stream, **_run_of(state)
        )

    def guard(fn: ReadingNode) -> NodeFunction:
        return _guarded(fn, node_id, step_of)

    return guard


class _Run(TypedDict):
    project_id: str
    run_config: RunConfig


def _stage_of(node_id: NodeId, definition: WorkflowDefinition) -> StageName | None:
    """The stage of a node in `definition`; none for a node outside every stage."""
    return definition.graph.nodes()[node_id].get("stage")


def _run_of(state: REState) -> _Run:
    """The project of the run and its settings, which a step reads instead of the state."""
    return _Run(
        project_id=state["project_id"], run_config=RunConfig.model_validate(state["run_config"])
    )


def _guarded[S: ReadingStep](
    fn: Callable[[REState, RunContext, S], REStateUpdate],
    node_id: NodeId,
    step_of: Callable[[REState, RunContext, ChangeSet], S],
) -> NodeFunction:
    """Run the node in its step, over a change set of its own, and hand its result to the run. A
    node that succeeds moves the run to the stage of the node in the definition, unless it names
    the stage that it moves to.

    Any exception becomes `error` and `status: failed` in the state, so the conditional edges drain
    the run to the graph exit, and the result of the step is a failure.
    """

    @wraps(fn)
    def run(state: REState, context: RunContext) -> REStateUpdate:
        definition = run_definition_of(context)
        stage = _stage_of(node_id, definition)
        changes = context.open_changes()
        step = step_of(state, context, changes)
        status = StepStatus.SUCCEEDED
        try:
            if isinstance(step, StepContext):
                step.brief, made = recaps_summed_up(step.brief, node_id, context)
                if made is not None:
                    step.summaries.append(made)
            update = fn(state, context, step)
        except StepWaitsForUser:
            # The step asked the user: it is not over, and runs again once the user answered,
            # writing again what it wrote so far, with the same keys.
            changes.discard()
            raise
        except Exception as exc:  # noqa: BLE001 - every failure of a node ends its step
            status = StepStatus.FAILED
            update = {
                "error": {
                    "code": run_code_of(exc),
                    "message": f"{fn.__name__}: {exc}",
                    "stage": state["current_stage"],
                },
                "status": RunStatus.FAILED,
            }
        if status == StepStatus.SUCCEEDED and stage is not None:
            update.setdefault("current_stage", stage)
        given: tuple[str, ...] = ()
        recap = None
        summaries = tuple(step.summaries) if status == StepStatus.SUCCEEDED else ()
        # A step that only reads is no step that a directive is for, and leaves no recap.
        if status == StepStatus.SUCCEEDED and isinstance(step, StepContext):
            given = tuple(step.brief.given)
            if leaves_recap(node_id, definition):
                iteration = int(state.get("iteration_count", 0))
                notes = agent_notes_kept(node_id, step.agent_notes, definition)
                recap = recap_of(step.brief.new, iteration, changes, notes)
        context.keep_result(
            StepResult(
                status,
                update,
                changes,
                tuple(step.reports),
                tuple(step.notes),
                given,
                recap,
                summaries,
            )
        )
        return update

    return run


__all__ = [
    "NodeFunction",
    "ReadingStep",
    "StepContext",
    "safe_node",
    "safe_reading_node",
]
