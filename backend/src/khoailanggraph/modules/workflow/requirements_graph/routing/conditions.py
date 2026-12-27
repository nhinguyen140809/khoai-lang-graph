"""The conditions that an edge of the definition may name: each reads the state of the run and
the edge, touches no store and calls no model."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.artifacts.validation_report import (
    ValidationVerdict,
)
from khoailanggraph.modules.workflow.requirements_graph.personas import orchestrator
from khoailanggraph.modules.workflow.requirements_graph.step.state import AnalystVerdict

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_entries import (
        ConditionName,
        EdgeDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_sections import (
        DefinitionGraph,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.state import REState

# A condition: whether it holds for the state of a run, at an edge of the graph.
type Condition = Callable[[REState, EdgeDefinition, DefinitionGraph], bool]


def _first_run(state: REState, _edge: EdgeDefinition, _graph: DefinitionGraph) -> bool:
    """The run is the first of its project, which no intent router read yet."""
    return bool(state.get("first_run", False))


def _routed_to(state: REState, edge: EdgeDefinition, _graph: DefinitionGraph) -> bool:
    """The intent router chose the target of the edge."""
    return str(state.get("routed_target", "")) == edge["target"]


def _questions_waiting(state: REState, edge: EdgeDefinition, graph: DefinitionGraph) -> bool:
    """The agent that the edge leaves left questions at the checkpoint that it leads to."""
    brief = graph.question_brief_key(edge["target"])
    return bool(state.get("review_briefs", {}).get(brief, {}).get("questions"))


def _interviews_complete(state: REState, _edge: EdgeDefinition, _graph: DefinitionGraph) -> bool:
    """Every persona of the round was interviewed."""
    return orchestrator.interviews_complete(state)


def _analyst_needs_interviews(
    state: REState, _edge: EdgeDefinition, _graph: DefinitionGraph
) -> bool:
    """The analyst found conflicts that only new interviews can settle."""
    return state.get("response_analyst_status") == AnalystVerdict.NEEDS_INTERVIEWS


def _validator_failed(state: REState, _edge: EdgeDefinition, _graph: DefinitionGraph) -> bool:
    """The validator found the results to fail its checks."""
    return state.get("response_validator_status") == ValidationVerdict.FAIL


CONDITIONS: Mapping[ConditionName, Condition] = {
    "first_run": _first_run,
    "routed_to": _routed_to,
    "questions_waiting": _questions_waiting,
    "interviews_complete": _interviews_complete,
    "analyst_needs_interviews": _analyst_needs_interviews,
    "validator_failed": _validator_failed,
}
