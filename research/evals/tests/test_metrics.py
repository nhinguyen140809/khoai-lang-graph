"""The metrics and the expectations, on small projects with known numbers."""

from __future__ import annotations

import pytest
from builders import EXPECT_A_LIMIT, case, item, link, project, run_data, span
from khoailanggraph_evals.expectations import missed
from khoailanggraph_evals.metrics import measure

FAILED = {"code": "x", "message": "y", "stage": "z"}


def test_an_expectation_reads_the_current_items_of_its_kinds():
    old = item("1", "spec_requirement", review_status="superseded", text="at most two hours")
    other = item("2", "persona", text="at most two hours")
    new = item("3", "spec_requirement", criteria=[{"text": "At most TWO HOURS"}])
    assert missed(case(), project(old, other)) == ["limit"]
    assert missed(case(), project(old, other, new)) == []


def test_an_expectation_leaves_out_the_fields_it_ignores():
    changed = item("1", "spec_requirement", statement="14 days", rationale="was two hours")
    expect = {**EXPECT_A_LIMIT, "min": 0, "max": 0}
    assert missed(case(expect=[expect]), project(changed)) == ["limit"]
    assert missed(case(expect=[{**expect, "ignoring": ["rationale"]}]), project(changed)) == []


@pytest.mark.parametrize(("run", "is_missed"), [(None, False), (1, True), (2, False)])
def test_steps_are_counted_in_all_runs_or_in_one(run, is_missed):
    of = case(messages=["More."], expect=[{"name": "s", "steps": "analyst", "run": run, "max": 1}])
    content = project(steps=(("planner",), ("analyst",)))
    assert missed(of, content) == (["s"] if is_missed else [])


def test_links_give_the_ratio_of_the_items_that_have_one():
    content = project(
        item("p1", "persona"),
        item("p2", "persona"),
        item("r1", "spec_requirement"),
        item("r2", "spec_requirement"),
        item("s1", "backlog_item"),
        links=(
            link("p1", "grounded_in", "o1"),
            link("r1", "derived_from", "n1"),
            link("s1", "derived_from", "r2"),
        ),
    )
    found = measure(run_data(content))
    assert found["personas_grounded"] == 0.5
    assert found["requirements_sourced"] == 0.5
    assert found["requirements_in_backlog"] == 0.5
    assert found["needs_quoted"] is None


def test_a_question_asked_again_in_one_interview_is_repeated():
    said = ["How do you book a room today?", "How do you book a room today, then?", "Who pays?"]
    messages = [
        item(str(at), "interview_message", speaker="interviewer", content=words)
        for at, words in enumerate(said)
    ]
    assert measure(run_data(project(*messages)))["repeated_questions"] == pytest.approx(1 / 3)


def test_the_spans_give_the_tokens_the_failures_and_the_problems():
    usage = {"gen_ai.usage.input_tokens": 100, "gen_ai.usage.cache_read.input_tokens": 25}
    found = measure(
        run_data(
            project(),
            span("chat", events=("khoai.answer.problem",), **usage),
            span("chat", status="ERROR"),
            span("execute_tool"),
        )
    )
    assert found["input_tokens"] == 100
    assert found["cache_read"] == 0.25
    assert found["failed_model_calls"] == 0.5
    assert found["failed_tool_calls"] == 0
    assert found["answer_problems"] == 1


def test_what_a_failed_run_used_is_not_measured():
    found = measure(run_data(project(), status="failed", error=FAILED))
    assert found["succeeded"] == 0
    assert found["cost_usd"] is None
