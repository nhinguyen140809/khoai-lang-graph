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
from khoailanggraph.modules.workflow.domain.step_status import StepStatus
from khoailanggraph.modules.workflow.requirements_engineering.entry_access import access_of
from khoailanggraph.modules.workflow.requirements_engineering.entry_reader import StagedEntryReader
from khoailanggraph.modules.workflow.requirements_engineering.step_changes import StepChanges
from khoailanggraph.modules.workflow.requirements_engineering.task_brief import TaskBrief, brief_of
from khoailanggraph.shared.types.errors import run_code_of
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from khoailanggraph.modules.workflow.application.ports import EntryReader
    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.domain.node_id import NodeId
    from khoailanggraph.modules.workflow.requirements_engineering.state import REState

# A node as the graph calls it: the state and the context of the run, and the update of the state.
type NodeFn = Callable[[REState, RunContext], dict[str, object]]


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


type WritingNode = Callable[[REState, RunContext, StepContext], dict[str, object]]
type ReadingNode = Callable[[REState, RunContext, ReadingStep], dict[str, object]]


def safe_node(node_id: NodeId) -> Callable[[WritingNode], NodeFn]:
    """The node `node_id` of the definition, which writes, as the graph calls it: it reads and
    writes the kinds that the definition gives it, and its failures end its step."""
    access = access_of(node_id)

    def guard(fn: WritingNode) -> NodeFn:
        return _guarded(
            fn,
            lambda state, context: StepContext(
                StagedEntryReader(context.changes.entries, access),
                context.note_stream,
                StepChanges(context.changes, access),
                brief_of(node_id, state, context.directive_sink),
                **_run_of(state),
            ),
        )

    return guard


def safe_reading_node(node_id: NodeId) -> Callable[[ReadingNode], NodeFn]:
    """The node `node_id` of the definition, which writes no entry, as the graph calls it: it is
    given no way to write one, and reads the kinds that the definition gives it."""
    access = access_of(node_id)

    def guard(fn: ReadingNode) -> NodeFn:
        return _guarded(
            fn,
            lambda state, context: ReadingStep(
                StagedEntryReader(context.changes.entries, access),
                context.note_stream,
                **_run_of(state),
            ),
        )

    return guard


class _Run(TypedDict):
    project_id: str
    run_config: RunConfig


def _run_of(state: REState) -> _Run:
    """The project of the run and its settings, which a step reads instead of the state."""
    return _Run(
        project_id=state["project_id"], run_config=RunConfig.model_validate(state["run_config"])
    )


def _guarded[S: ReadingStep](
    fn: Callable[[REState, RunContext, S], dict[str, object]],
    step_of: Callable[[REState, RunContext], S],
) -> NodeFn:
    """Run the node in its step, and hand its result to the run.

    Any exception becomes `error` and `status: failed` in the state, so the conditional edges drain
    the run to the graph exit, and the result of the step is a failure.
    """

    @wraps(fn)
    def run(state: REState, context: RunContext) -> dict[str, object]:
        step = step_of(state, context)
        status = StepStatus.SUCCEEDED
        try:
            update = fn(state, context, step)
        except Exception as exc:  # noqa: BLE001 - every failure of a node ends its step
            status = StepStatus.FAILED
            update = {
                "error": {
                    "code": run_code_of(exc),
                    "message": f"{fn.__name__}: {exc}",
                    "stage": str(state.get("current_stage", "")),
                },
                "status": RunStatus.FAILED,
            }
        given: tuple[str, ...] = ()
        # A step that only reads is no step that a directive is for.
        if status == StepStatus.SUCCEEDED and isinstance(step, StepContext):
            given = tuple(step.brief.given)
        context.keep_result(
            StepResult(
                status, update, context.changes, tuple(step.reports), tuple(step.notes), given
            )
        )
        return update

    return run


__all__ = [
    "NodeFn",
    "ReadingStep",
    "StepContext",
    "safe_node",
    "safe_reading_node",
]
