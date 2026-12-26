"""The search queries that a plan suggests."""

from __future__ import annotations

from khoailanggraph.modules.workflow.requirements_graph.research.plan_queries import (
    research_queries,
)


def test_the_queries_follow_the_plan() -> None:
    queries = research_queries(
        ["Mentor profiles, vetting, and verification expectations."],
        ["University students seeking mentorship, spanning levels."],
    )

    assert queries == [
        "University students seeking mentorship needs",
        "Mentor profiles vetting verification",
    ]


def test_a_plan_without_terms_is_searched_by_the_idea() -> None:
    assert research_queries([], [""], "An app for booking study rooms") == [
        "app booking study rooms stakeholder needs"
    ]
