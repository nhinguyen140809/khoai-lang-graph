"""The task brief of a step: the directives for its node, new ones apart from those it had."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from khoailanggraph.modules.workflow import DirectiveSource
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.step.task_brief import (
    TaskBrief,
    brief_of,
)
from support.in_memory_sinks import InMemoryDirectiveSink

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow import REState

HANDLED_HEADING = "Asked before in this run and already done"


def _run_with(
    *directives: tuple[str, str, bool], source: DirectiveSource = DirectiveSource.MESSAGE
) -> tuple[REState, InMemoryDirectiveSink]:
    """A run whose directives are for these nodes, with these words, received or not."""
    sink = InMemoryDirectiveSink()
    ids = []
    for node, words, received in directives:
        directive_id = sink.create_directive(
            "run-1",
            "rework",
            target_node=node,
            source=source,
            iteration=0,
            instruction=words,
            items=[],
        )
        sink.rows[-1]["consumed_by_step_id"] = "step-1" if received else None
        ids.append(directive_id)
    state = cast("REState", {"rework_directives": ids, "checkpoint_outcomes": []})
    return state, sink


def test_a_step_is_given_only_the_directives_for_its_node_newest_first() -> None:
    state, sink = _run_with(
        ("requirement_engineer", "Work offline.", False),
        ("planner", "Add the faculty.", False),
        ("requirement_engineer", "Add a dark mode.", False),
    )

    brief = brief_of(node_ids.REQUIREMENT_ENGINEER, state, sink)

    assert [directive["instruction"] for directive in brief.new] == [
        "Add a dark mode.",
        "Work offline.",
    ]
    assert brief.given == [directive["id"] for directive in brief.new]


def test_a_message_that_went_to_an_earlier_node_is_shown_with_that_node() -> None:
    state, sink = _run_with(("corpus_builder", "Find the voice of the caretaker.", False))

    told = brief_of(node_ids.PERSONA_GENERATOR, state, sink).instruction()

    assert "`corpus_builder`" in told
    assert told.index("`corpus_builder`") < told.index("Find the voice of the caretaker.")
    assert brief_of(node_ids.CORPUS_BUILDER, state, sink).new[0]["instruction"] == (
        "Find the voice of the caretaker."
    )


def test_a_directive_of_the_validation_stays_with_its_own_node() -> None:
    state, sink = _run_with(
        ("requirement_engineer", "Fix REQ-004.", False), source=DirectiveSource.VALIDATION
    )

    assert brief_of(node_ids.BACKLOG_MANAGER, state, sink).instruction() == ""


def test_what_the_step_had_before_comes_apart_and_after_what_is_new() -> None:
    state, sink = _run_with(
        ("requirement_engineer", "Work offline.", True),
        ("requirement_engineer", "Add a dark mode.", False),
    )

    brief = brief_of(node_ids.REQUIREMENT_ENGINEER, state, sink)
    told = brief.instruction()

    assert brief.given == [brief.new[0]["id"]]
    assert told.index("Add a dark mode.") < told.index(HANDLED_HEADING)
    assert told.index(HANDLED_HEADING) < told.index("Work offline.")


def test_what_the_user_says_again_is_not_listed_as_done() -> None:
    state, sink = _run_with(("requirement_engineer", "Name the booking window.", True))

    told = brief_of(node_ids.REQUIREMENT_ENGINEER, state, sink).instruction(
        "Name the booking window."
    )

    assert told == "Name the booking window."


def test_what_was_done_stays_listed_when_a_new_instruction_only_contains_its_words() -> None:
    state, sink = _run_with(
        ("requirement_engineer", "Add a persona.", True),
        ("requirement_engineer", "Add a persona for the nurses.", False),
    )

    told = brief_of(node_ids.REQUIREMENT_ENGINEER, state, sink).instruction()

    assert told.index(HANDLED_HEADING) < told.index("- Add a persona.")


def test_a_step_without_directives_is_told_only_what_the_user_decided() -> None:
    assert TaskBrief().instruction("Keep the cost under 5 dollars.") == (
        "Keep the cost under 5 dollars."
    )
    assert TaskBrief().given == []
