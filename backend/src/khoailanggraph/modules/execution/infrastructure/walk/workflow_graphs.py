"""The graphs that the walks of a process run, each compiled once with the saver of the process."""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.walk.checkpoints import WalkGraphs
from khoailanggraph.modules.execution.application.walk.graph_walker import ThreadCheckpointStore
from khoailanggraph.modules.execution.infrastructure.walk.langgraph_graph import compile_blueprint
from khoailanggraph.modules.execution.infrastructure.walk.langgraph_interrupts import (
    answer_input,
    wait_for_user,
)

if TYPE_CHECKING:
    from langgraph.checkpoint.base import BaseCheckpointSaver

    from khoailanggraph.modules.execution.infrastructure.walk.langgraph_graph import CompiledGraph


class WorkflowGraphs(WalkGraphs):
    """The graph of each workflow and version, compiled once with the saver of the process, and
    the store of the states that its walks keep."""

    def __init__(self, saver: BaseCheckpointSaver[str]) -> None:
        self._saver = saver
        self._graphs: dict[tuple[str, int], CompiledGraph] = {}

    @override
    def wait_for_user(self, asked: str) -> str:
        """See the port: an interrupt of the graph."""
        return wait_for_user(asked)

    @override
    def answer_input(self, answer: str) -> object:
        """See the port: a command that resumes the graph."""
        return answer_input(answer)

    def graph_of(self, workflow_name: str, version: int) -> CompiledGraph:
        """See the port. Raises `ValueError` for a workflow whose runs walk no graph and for a
        version that was never published."""
        key = (workflow_name, version)
        if key not in self._graphs:
            self._graphs[key] = compile_blueprint(
                workflow.blueprint_of(workflow_name, version), self._saver
            )
        return self._graphs[key]

    def checkpoints_of(self, workflow_name: str, version: int) -> ThreadCheckpointStore:
        """See the port."""
        return ThreadCheckpointStore(
            self.graph_of(workflow_name, version),
            self._saver.delete_thread,
            workflow.blueprint_of(workflow_name, version).source_into,
        )
