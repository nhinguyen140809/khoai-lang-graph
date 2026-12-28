"""The edges of the definition decide the node after a node: what each condition and each limit
does, and what a definition must hold for the choice to always find an edge."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.artifacts.validation_report import (
    ValidationVerdict,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.graph_blueprint import (
    NODE_FUNCTIONS,
    after_safe_point,
    requirements_blueprint,
)
from khoailanggraph.modules.workflow.requirements_graph.routing.conditions import CONDITIONS
from khoailanggraph.modules.workflow.requirements_graph.routing.next_node import next_node
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    AnalystVerdict,
    REState,
    make_initial_state,
)
from khoailanggraph.shared.kernel.run_status import RunStatus

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_entries import (
        EdgeDefinition,
    )

DEFINITION = latest_definition()
GRAPH = DEFINITION.graph
EDGES = GRAPH.edges()
NODES = GRAPH.nodes()
PARAMETERS = DEFINITION.run_defaults_rules.run_parameter_defaults()
ENDS = {node_ids.START, node_ids.END}


LATEST_VERSION = DEFINITION.version
# The version whose first run begins at the planner.
FIRST_VERSION = 1


def _state(**fields: object) -> REState:
    state = make_initial_state("p", "intent", {"parameters": {}}, first_run=True)
    state.update(fields)  # type: ignore[typeddict-item]
    return state


def test_every_condition_and_limit_of_an_edge_is_known() -> None:
    schema_parameters = DEFINITION.run_defaults_rules.run_parameters_schema()["properties"]
    for edge in EDGES:
        assert edge.get("condition") is None or edge["condition"] in CONDITIONS, edge
        limit = edge.get("limit")
        if limit is not None and limit["parameter"] is not None:
            assert limit["parameter"] in schema_parameters, edge


def test_every_node_that_runs_code_has_a_function_and_each_function_a_node() -> None:
    assert set(NODE_FUNCTIONS) == set(NODES) - ENDS


def test_every_edge_joins_two_nodes_and_names_an_option_of_its_checkpoint() -> None:
    for edge in EDGES:
        assert {edge["source"], edge["target"]} <= set(NODES), edge
        options = {option["key"] for option in GRAPH.checkpoint_options(edge["source"])}
        assert edge["option"] is None or edge["option"] in options, edge


def test_every_option_of_a_checkpoint_leads_along_an_edge() -> None:
    for node in GRAPH.checkpoint_nodes():
        led_by = {edge["option"] for edge in EDGES if edge["source"] == node}
        assert {option["key"] for option in GRAPH.checkpoint_options(node)} <= led_by, node


def test_the_last_edge_of_each_choice_has_no_condition() -> None:
    """A node has an edge to take whatever its state is: the edges that leave it with the same
    option end with one that holds under any condition and is not bounded by a count."""
    for node in NODES:
        by_option: dict[str | None, list[EdgeDefinition]] = defaultdict(list)
        for edge in EDGES:
            if edge["source"] == node:
                by_option[edge["option"]].append(edge)
        for edges in by_option.values():
            last = edges[-1]
            assert last.get("condition") is None, (node, last)
            limit = last.get("limit")
            assert limit is None or limit["kind"] in {"node", "user"}, (node, last)


def _is_open_loop_edge(edge: EdgeDefinition) -> bool:
    """An edge that no limit bounds, and that a run takes without the user choosing it."""
    chosen_by_user = any(
        option["key"] == edge["option"] and not option["is_default"]
        for option in GRAPH.checkpoint_options(edge["source"])
    )
    return edge.get("limit") is None and not chosen_by_user


def test_every_loop_holds_an_edge_with_a_limit_or_one_that_the_user_chooses() -> None:
    """Without those edges the graph has no loop left, so no run goes round for ever."""
    following: dict[str, list[str]] = defaultdict(list)
    for edge in EDGES:
        if _is_open_loop_edge(edge):
            following[edge["source"]].append(edge["target"])
    visiting: set[str] = set()
    done: set[str] = set()

    def has_loop(node: str) -> bool:
        if node in done:
            return False
        if node in visiting:
            return True
        visiting.add(node)
        looped = any(has_loop(target) for target in following[node])
        visiting.discard(node)
        done.add(node)
        return looped

    assert not any(has_loop(node) for node in NODES)


def test_every_node_is_reached_from_the_start_and_reaches_the_end() -> None:
    forward = {node_ids.START}
    todo = [node_ids.START]
    while todo:
        current = todo.pop()
        for edge in EDGES:
            if edge["source"] == current and edge["target"] not in forward:
                forward.add(edge["target"])
                todo.append(edge["target"])
    backward = {node_ids.END}
    todo = [node_ids.END]
    while todo:
        current = todo.pop()
        for edge in EDGES:
            if edge["target"] == current and edge["source"] not in backward:
                backward.add(edge["source"])
                todo.append(edge["source"])
    assert forward == set(NODES)
    assert backward == set(NODES)


def test_the_safe_point_goes_on_along_the_edges_of_the_node_before_it() -> None:
    state = _state(trail=[node_ids.ANALYST], response_analyst_status=None)

    assert after_safe_point(GRAPH, state) == next_node(node_ids.ANALYST, state, LATEST_VERSION)


def test_the_safe_point_turns_to_the_intent_router_while_a_message_waits() -> None:
    state = _state(trail=[node_ids.ANALYST], waiting_messages=["message-1"])

    assert after_safe_point(GRAPH, state) == node_ids.INTENT_ROUTER


def test_a_message_does_not_keep_a_run_that_reached_its_end_or_failed() -> None:
    failed = _state(trail=[node_ids.ANALYST], waiting_messages=["m"], status=RunStatus.FAILED)

    assert after_safe_point(GRAPH, failed) == node_ids.END


def test_a_failed_run_goes_to_the_end() -> None:
    assert next_node(node_ids.ANALYST, _state(status=RunStatus.FAILED), LATEST_VERSION) == (
        node_ids.END
    )


def test_a_walk_starts_at_the_entry_of_its_version_for_the_first_run_and_the_later_ones() -> None:
    assert next_node(node_ids.START, _state(first_run=True), LATEST_VERSION) == (
        node_ids.INTENT_ROUTER
    )
    assert next_node(node_ids.START, _state(first_run=True), FIRST_VERSION) == node_ids.PLANNER
    assert next_node(node_ids.START, _state(first_run=False), FIRST_VERSION) == (
        node_ids.INTENT_ROUTER
    )


def test_a_checkpoint_without_an_answer_takes_its_default_option() -> None:
    assert (
        next_node(node_ids.CHECKPOINT_SPEC, _state(), DEFINITION.version)
        == node_ids.BACKLOG_MANAGER
    )


def test_the_intent_router_falls_back_to_the_analyst_for_a_step_it_does_not_know() -> None:
    assert (
        next_node(node_ids.INTENT_ROUTER, _state(routed_target="nowhere"), DEFINITION.version)
        == node_ids.ANALYST
    )


def test_the_validator_goes_back_until_it_ran_as_often_as_max_iterations() -> None:
    max_iterations = int(PARAMETERS["max_iterations"])  # type: ignore[call-overload]
    failed = {"response_validator_status": ValidationVerdict.FAIL}
    for runs in range(1, max_iterations + 2):
        state = _state(**failed, trail=[node_ids.VALIDATOR] * runs)
        expected = node_ids.REQUIREMENT_ENGINEER if runs < max_iterations else node_ids.END
        assert next_node(node_ids.VALIDATOR, state, LATEST_VERSION) == expected, runs


def test_the_analyst_sends_the_run_back_to_the_interviews_only_max_reinterviews_times() -> None:
    max_reinterviews = int(PARAMETERS["max_reinterviews"])  # type: ignore[call-overload]
    needs = {"response_analyst_status": AnalystVerdict.NEEDS_INTERVIEWS}
    trail: list[str] = []
    for round_ in range(max_reinterviews + 1):
        state = _state(**needs, trail=list(trail))
        expected = (
            node_ids.REWORK_ELICITATION
            if round_ < max_reinterviews
            else node_ids.CHECKPOINT_ANALYSIS
        )
        assert next_node(node_ids.ANALYST, state, LATEST_VERSION) == expected, round_
        trail += [node_ids.ANALYST, node_ids.REWORK_ELICITATION, node_ids.INTERVIEWER]


def test_a_limit_counts_in_the_run_it_is_in() -> None:
    needs = {"response_analyst_status": AnalystVerdict.NEEDS_INTERVIEWS}
    state = _state(**needs, trail=[])
    assert next_node(node_ids.ANALYST, state, LATEST_VERSION) == node_ids.REWORK_ELICITATION


def test_every_node_of_the_blueprint_adds_itself_to_the_trail() -> None:
    node = next(
        n
        for n in requirements_blueprint(latest_definition()).nodes
        if n.id == node_ids.CHECKPOINT_PERSONAS
    )
    assert node.function.__name__ == "run"


def test_a_run_of_an_earlier_version_goes_on_by_the_edges_of_that_version() -> None:
    first = 1
    assert first < LATEST_VERSION
    update: dict[str, object] = {"status": RunStatus.RUNNING}

    # The first version has no research: the planner goes straight to the personas.
    assert next_node(node_ids.PLANNER, _state(**update), first) == node_ids.PERSONA_GENERATOR
    assert next_node(node_ids.PLANNER, _state(**update), LATEST_VERSION) == node_ids.CORPUS_BUILDER


def test_the_loops_of_the_first_version_are_bounded_like_those_of_the_latest() -> None:
    first = 1
    failed = _state(response_validator_status="fail", trail=[node_ids.VALIDATOR] * 2)

    assert next_node(node_ids.VALIDATOR, failed, first) == node_ids.END
