"""The sample requests of the intent router: each can be answered from what the router reads, and
the measuring script judges an answer as the request says. No model is called."""

from __future__ import annotations

from collections import Counter
from types import SimpleNamespace
from typing import Any

import pytest

from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.routing.router_targets import router_targets
from support.scripts import load_script

STEPS = {target.node for target in router_targets(latest_definition())}
# The tests give the answer themselves, so no model is asked.
NO_MODEL: Any = SimpleNamespace(client=None, settings=None)


script = load_script("measure_routing")
PROJECTS, REQUESTS = script.read_requests()
each_request = pytest.mark.parametrize("request_", REQUESTS, ids=lambda request: request.key)


def test_the_requests_cover_every_step_and_every_project() -> None:
    assert {step for request in REQUESTS for step in request.expected} == {*STEPS, script.ASK}
    assert {request.project for request in REQUESTS} == set(PROJECTS)
    assert max(Counter(request.key for request in REQUESTS).values()) == 1


@each_request
def test_a_request_names_items_of_its_project(request_: Any) -> None:
    listed = PROJECTS[request_.project].listed_keys()
    assert {*(request_.about or ()), *request_.may_name} <= listed


@each_request
def test_the_router_reads_the_whole_request(request_: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The model gets every message, the history and each item that the answer is to name."""
    prompts: list[str] = []

    def answer(*args: Any) -> SimpleNamespace:
        prompts.append("\n".join(args[3].values()))
        return SimpleNamespace(target_node="planner", about=["PER-001"])

    monkeypatch.setattr(script, "run_role_loop", answer)

    choice = script.choose(NO_MODEL, request_, PROJECTS[request_.project])

    assert choice == script.Choice("planner", ("PER-001",))
    for text in [*request_.messages, *request_.history, *(request_.about or ())]:
        assert text in prompts[0]


@pytest.mark.parametrize(
    ("message", "told"), [("Change REQ-099.", "REQ-099"), ("Change REQ-001.", "(none)")]
)
def test_the_router_is_told_which_keys_are_missing(
    message: str, told: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    given: dict[str, str] = {}

    def answer(*args: Any) -> SimpleNamespace:
        given.update(args[3])
        return SimpleNamespace(target_node="planner", about=[])

    monkeypatch.setattr(script, "run_role_loop", answer)
    script.choose(
        NO_MODEL, script.Request("k", "study_rooms", [message], []), PROJECTS["study_rooms"]
    )
    assert given["missing_keys"] == told


def test_a_router_that_asks_the_user_chose_to_ask(monkeypatch: pytest.MonkeyPatch) -> None:
    def asks(*_args: Any) -> SimpleNamespace:
        raise script.RouterAskedError

    monkeypatch.setattr(script, "run_role_loop", asks)
    request = script.Request("k", "study_rooms", ["Change the limit."], [script.ASK])

    assert script.choose(NO_MODEL, request, PROJECTS["study_rooms"]) == script.Choice(script.ASK)


@each_request
def test_only_the_expected_steps_are_right(request_: Any) -> None:
    right = {
        step for step in {*STEPS, script.ASK} if script.step_is_right(request_, script.Choice(step))
    }
    assert right == set(request_.expected)


@pytest.mark.parametrize(
    ("named", "is_right"),
    [
        (["FR-001"], True),
        (["FR-001", "US-001"], True),
        ([], False),
        (["US-001"], False),
        (["FR-001", "FR-002"], False),
    ],
    ids=["needed", "needed and allowed", "nothing", "only allowed", "one too many"],
)
def test_the_named_items_are_the_needed_ones_and_no_others(
    named: list[str],
    is_right: bool,  # noqa: FBT001 - a column of the table
) -> None:
    request = script.Request("k", "p", ["m"], ["analyst"], about=["FR-001"], may_name=["US-001"])
    assert script.items_are_right(request, script.Choice("analyst", tuple(named))) == is_right


def test_a_call_that_fails_is_a_wrong_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise TimeoutError

    monkeypatch.setattr(script, "run_role_loop", refuse)
    choice = script.choose(NO_MODEL, REQUESTS[0], PROJECTS[REQUESTS[0].project])
    assert choice.step == "failed (TimeoutError)"
    assert not script.step_is_right(REQUESTS[0], choice)
