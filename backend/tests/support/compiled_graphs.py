"""The requirements graph compiled the way a walk compiles it, for the tests that run it whole."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.execution.infrastructure.walk.langgraph_graph import compile_blueprint
from khoailanggraph.modules.workflow import latest_definition, requirements_blueprint

if TYPE_CHECKING:
    from khoailanggraph.modules.execution.infrastructure.walk.langgraph_graph import CompiledGraph


def compiled_requirements_graph() -> CompiledGraph:
    """The graph of the requirements workflow, as LangGraph runs it."""
    return compile_blueprint(requirements_blueprint(latest_definition()))
