"""The steps that the intent router may choose come from the edges of the definition."""

from __future__ import annotations

from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.routing.router_targets import (
    RouterTarget,
    router_targets,
    target_lines,
)
from khoailanggraph.shared.kernel.node_id import NodeId


def test_the_targets_follow_the_order_of_the_stages_and_not_of_the_edges() -> None:
    definition = latest_definition()
    nodes = definition.graph.nodes()
    stages = list(definition.graph.stages())

    positions = [stages.index(nodes[target.node]["stage"]) for target in router_targets(definition)]

    assert positions == sorted(positions)
    assert [target.node for target in router_targets(definition)][-2:] == [
        node_ids.REQUIREMENT_ENGINEER,
        node_ids.BACKLOG_MANAGER,
    ]


def test_every_target_of_the_latest_definition_says_when_the_router_chooses_it() -> None:
    assert all(target.when for target in router_targets(latest_definition()))


def test_a_target_without_words_is_listed_by_its_name_alone() -> None:
    lines = target_lines(
        [RouterTarget(NodeId("planner"), "the idea changes."), RouterTarget(NodeId("analyst"), "")]
    )

    assert lines == "- `planner`: the idea changes.\n- `analyst`"
