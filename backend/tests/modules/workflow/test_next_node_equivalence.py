"""While the routing functions of the code and the edges of the definition both exist, they send
every state of a run to the same node. This file goes with the routing functions."""

from __future__ import annotations

from itertools import product
from typing import TYPE_CHECKING

import pytest

from khoailanggraph.modules.artifacts.domain.content.artifacts.validation_report import (
    ValidationVerdict,
)
from khoailanggraph.modules.workflow.requirements_graph import legacy_routing as legacy
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.routing.next_node import next_node_in
from khoailanggraph.modules.workflow.requirements_graph.routing.router_targets import router_targets
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    AnalystVerdict,
    REState,
    make_initial_state,
)
from khoailanggraph.shared.kernel.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Callable

    from khoailanggraph.shared.kernel.node_id import NodeId

GRAPH = latest_definition().graph
# Where the legacy route of a node is: the routers that read the state, and the checkpoints.
LEGACY_ROUTES: dict[NodeId, Callable[[REState], str]] = {
    node_ids.INTENT_ROUTER: legacy.route_after_intent_router,
    node_ids.PLANNER: legacy.route_after_planner,
    node_ids.PERSONA_GENERATOR: legacy.route_after_persona_generator,
    node_ids.INTERVIEWER: legacy.route_after_interviewer,
    node_ids.ANALYST: legacy.route_after_analyst,
    node_ids.REQUIREMENT_ENGINEER: legacy.route_after_requirement_engineer,
    node_ids.VALIDATOR: legacy.route_after_validator,
    **legacy.CHECKPOINT_ROUTES,
}
STATUSES = [RunStatus.RUNNING, RunStatus.FAILED, RunStatus.INTERRUPTED]
OPTIONS = {
    node: [None, *(option["key"] for option in GRAPH.checkpoint_options(node))]
    for node in (
        node_ids.CHECKPOINT_PERSONAS,
        node_ids.CHECKPOINT_ANALYSIS,
        node_ids.CHECKPOINT_SPEC,
    )
}
TARGETS = [*router_targets(), node_ids.ASK_MESSAGE, "nowhere"]


def _state(**fields: object) -> REState:
    state = make_initial_state("p", "intent", {"parameters": {"max_iterations": 2}}, first_run=True)
    state.update(fields)  # type: ignore[typeddict-item]
    return state


def _briefs(*, waiting: bool) -> dict[str, dict[str, object]]:
    return {node: {"questions": [{"key": "q"}] if waiting else []} for node in GRAPH.nodes()}


def _outcomes(node: NodeId, option: str | None) -> list[dict[str, object]]:
    if option is None:
        return []
    return [{"node": node, "option": option, "feedback": "", "automatic": False}]


@pytest.mark.parametrize("node", sorted(LEGACY_ROUTES))
def test_a_node_goes_where_the_legacy_route_goes(node: NodeId) -> None:
    options = OPTIONS.get(node, [None])
    for status, stop, analyst, target, waiting, option in product(
        STATUSES,
        [False, True],
        [None, *AnalystVerdict],
        TARGETS,
        [False, True],
        options,
    ):
        state = _state(
            status=status,
            interviewer_stop=stop,
            response_analyst_status=analyst,
            routed_target=target,
            review_briefs=_briefs(waiting=waiting),
            checkpoint_outcomes=_outcomes(node, option),
        )
        assert str(next_node_in(GRAPH, node, state)) == LEGACY_ROUTES[node](state), (
            node,
            status,
            stop,
            analyst,
            target,
            waiting,
            option,
        )


def test_the_validator_goes_back_until_the_guard_closes_the_run() -> None:
    for verdict in [None, *ValidationVerdict]:
        for runs, status in [(1, RunStatus.RUNNING), (2, RunStatus.SUCCEEDED)]:
            state = _state(
                status=status,
                response_validator_status=verdict,
                trail=[node_ids.VALIDATOR] * runs,
            )
            assert str(next_node_in(GRAPH, node_ids.VALIDATOR, state)) == (
                legacy.route_after_validator(state)
            ), (verdict, runs, status)


def test_a_walk_starts_where_it_says_or_at_the_intent_router() -> None:
    for start_at in ["", node_ids.ANALYST, node_ids.CHECKPOINT_SPEC]:
        state = _state(start_at=start_at)
        assert str(next_node_in(GRAPH, node_ids.START, state)) == legacy.route_start(state)
