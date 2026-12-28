"""The spans of a run. A trace holds one walk of it: a run that waits for the user goes on in
another trace, perhaps of another process, and the id of the run finds them all."""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.change_sets.changes import (
    ItemAdded,
    ItemDeleted,
    ItemSuperseded,
    LinkAdded,
)
from khoailanggraph.modules.execution.application.walk.ports import WalkTrace
from khoailanggraph.shared.observability.genai import workflow_attributes
from khoailanggraph.shared.observability.tracing import OpenSpan, open_span, span

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from khoailanggraph.modules.artifacts.domain.change_sets.changes import Change
    from khoailanggraph.modules.runs import RunStep
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, RunId, ThreadId


class SpanWalkTrace(WalkTrace):
    """The trace of one walk of a run: the span of the walk and the one of its current step."""

    def __init__(self, root: OpenSpan) -> None:
        self._root = root
        self._step: OpenSpan | None = None

    def begin_step(self, step: RunStep) -> None:
        """A step starts; the calls it makes are inside its span."""
        attributes = {
            "khoai.run_id": str(step.run_id),
            "khoai.step_id": str(step.id),
            "khoai.node": step.node,
            "khoai.agent_role": step.agent_role,
            "khoai.iteration": step.iteration,
        }
        self._step = open_span(f"step {step.node}", attributes, span_type=OpenSpan)

    def save(self, changes: Sequence[Change]) -> None:
        """The step succeeded, and its changes are about to be saved."""
        if self._step is None:
            return
        counts = {
            "items_created": sum(isinstance(change, ItemAdded) for change in changes),
            "items_superseded": sum(isinstance(change, ItemSuperseded) for change in changes),
            "items_deleted": sum(isinstance(change, ItemDeleted) for change in changes),
            "links_created": sum(isinstance(change, LinkAdded) for change in changes),
        }
        self._step.add_event("save", counts, {})

    def end_step(self, error: str | None = None) -> None:
        """The step ended, with the error it failed with if any."""
        if self._step is None:
            return
        if error is not None:
            self.fail(error)
        self._step.end()
        self._step = None

    def fail(self, error: BaseException | str) -> None:
        """The walk stops because of the error, in its step if one is open."""
        for opened in (self._step, self._root):
            if opened is not None:
                opened.fail(error)


@contextmanager
def walk_trace(
    *,
    run_id: RunId,
    thread_id: ThreadId,
    project_id: ProjectId,
    workflow_name: str,
    is_resumed: bool = False,
) -> Iterator[SpanWalkTrace]:
    """The trace around one walk of a run of `workflow_name`."""
    attributes = {
        **workflow_attributes(workflow_name, str(thread_id)),
        "khoai.run_id": str(run_id),
        "khoai.project_id": str(project_id),
        "khoai.resumed": is_resumed,
    }
    name = f"invoke_workflow {workflow_name}"
    with span(name, attributes, new_trace=True, span_type=OpenSpan) as root:
        trace = SpanWalkTrace(root)
        try:
            yield trace
        finally:
            trace.end_step()
