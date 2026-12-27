"""An update changes the state as the graph applies it: the lists with a reducer gain its items,
every other field takes its value; the update between two states is what turns one into the
other."""

import pytest

from khoailanggraph.modules.workflow import state_after, update_between


def test_a_list_with_a_reducer_gains_the_items_and_another_field_is_replaced() -> None:
    after = state_after(
        {"trail": ["planner"], "human_feedback": [], "routed_target": ""},
        {"trail": ["researcher"], "routed_target": "researcher"},
    )

    assert after == {
        "trail": ["planner", "researcher"],
        "human_feedback": [],
        "routed_target": "researcher",
    }


def test_the_update_between_two_states_holds_what_changed_and_turns_one_into_the_other() -> None:
    before = {"trail": ["planner"], "status": "interrupted", "routed_target": ""}
    after = {"trail": ["planner", "checkpoint_plan"], "status": "running", "routed_target": ""}

    update = update_between(before, after)

    assert update == {"trail": ["checkpoint_plan"], "status": "running"}
    assert state_after(before, update) == after


def test_a_list_with_a_reducer_that_lost_items_makes_no_update() -> None:
    with pytest.raises(ValueError, match="trail"):
        update_between({"trail": ["planner", "researcher"]}, {"trail": ["planner"]})
