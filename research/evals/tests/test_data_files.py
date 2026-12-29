"""The cases, experiments and thresholds of this folder fit the product."""

from __future__ import annotations

import pytest
from builders import EXPECT_A_LIMIT, case
from khoailanggraph_evals.cases import load_cases, select_cases
from khoailanggraph_evals.checks import all_problems, case_problems, experiment_problems
from khoailanggraph_evals.experiment import Experiment
from khoailanggraph_evals.paths import CASES, EXPERIMENTS, THRESHOLDS


def test_the_data_files_name_only_what_the_product_has():
    assert all_problems(load_cases(CASES), EXPERIMENTS, THRESHOLDS) == []


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        (
            {"decisions": [{"checkpoint": "nowhere"}]},
            "the run never stops at a node named 'nowhere'",
        ),
        ({"decisions": [{"checkpoint": "checkpoint_spec", "option": "x"}]}, "has no option 'x'"),
        (
            {"decisions": [{"checkpoint": "checkpoint_spec", "option": "not_ok"}]},
            "needs a feedback",
        ),
        ({"expect": [{"name": "a", "items": ["x"], "matching": ["a"]}]}, "no kind of item"),
        ({"expect": [{"name": "a", "steps": "x"}]}, "no step is named 'x'"),
        ({"expect": [{"name": "a", "steps": "analyst", "run": 2}]}, "the case has no run 2"),
    ],
)
def test_a_name_that_the_workflow_does_not_have_is_found(changes, problem):
    (found,) = case_problems(case(**changes))
    assert problem in found


def test_the_configuration_of_an_experiment_is_checked():
    experiment = Experiment.model_validate(
        {
            "question": "?",
            "cases": ["missing"],
            "repeats": 1,
            "max_steps": 1,
            "run_timeout_minutes": 1,
            "max_run_cost_usd": 1,
            "max_total_cost_usd": 1,
            "variants": {
                "new": {"models": {"poet": "m"}, "parameters": {"p": 1}, "settings": {"S": 1}}
            },
        }
    )
    assert experiment_problems(experiment, {}) == [
        "no set and no case is named 'missing'",
        "no agent role is named 'poet'",
        "no run parameter is named 'p'",
        "no setting of config/app.yaml is named 'S'",
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"unknown": 1},
        {"expect": [{**EXPECT_A_LIMIT, "matching": ["("]}]},
        {"expect": [{**EXPECT_A_LIMIT, "min": 2, "max": 1}]},
        {"expect": [EXPECT_A_LIMIT, EXPECT_A_LIMIT]},
    ],
)
def test_a_case_that_cannot_be_read_is_refused(changes):
    with pytest.raises(ValueError, match=r"rooms|Extra inputs|regular expression|below min"):
        case(**changes)


def test_a_name_means_a_set_or_one_case_and_each_case_comes_once():
    cases = {name: case(id=name, sets=sets) for name, sets in [("a", ["dev"]), ("b", ["smoke"])]}
    assert [chosen.id for chosen in select_cases(cases, ["dev", "b", "a"])] == ["a", "b"]


def test_only_what_the_run_is_given_changes_the_input_digest():
    original = case()
    assert case(purpose="Another.", expect=[{"name": "n", "steps": "analyst"}]).input_digest == (
        original.input_digest
    )
    assert case(idea="Another.").input_digest != original.input_digest
