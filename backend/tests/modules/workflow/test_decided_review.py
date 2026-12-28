"""What a checkpoint does with the answers of the user to questions that no review follows."""

from __future__ import annotations

from typing import Any

from khoailanggraph.modules.workflow.requirements_graph.decided_review import settled_idea
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)

LATEST_VERSION = latest_definition().version


def test_the_answers_about_a_message_go_back_to_the_router_with_the_message() -> None:
    state: Any = {
        "initial_intent": "A booking app",
        "review_briefs": {"ask_message": {"message": "1. Change the limit"}},
    }
    update = settled_idea(
        state, node_ids.ASK_MESSAGE, node_ids.INTENT_ROUTER, ["- Which: length"], LATEST_VERSION
    )

    answered = update["review_briefs"][node_ids.ASK_MESSAGE]["answered_message"]
    assert answered.startswith("1. Change the limit")
    assert "- Which: length" in answered
    assert "initial_intent" not in update

    blank: Any = {"review_briefs": {"ask_message": {"message": "1. Change it"}}}
    unanswered = settled_idea(
        blank, node_ids.ASK_MESSAGE, node_ids.INTENT_ROUTER, [], LATEST_VERSION
    )
    assert (
        "left the questions unanswered"
        in unanswered["review_briefs"][node_ids.ASK_MESSAGE]["answered_message"]
    )
