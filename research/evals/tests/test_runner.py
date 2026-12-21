"""The runner goes on where it stopped, mixes nothing and stays within the cost limit."""

from __future__ import annotations

import pytest
from builders import CODE, case, job, record
from khoailanggraph_evals.cases import load_cases
from khoailanggraph_evals.experiment import Experiment, load_experiment
from khoailanggraph_evals.paths import CASES, EXPERIMENTS
from khoailanggraph_evals.records import RunFolder
from khoailanggraph_evals.report import summary_of
from khoailanggraph_evals.runner import Spending, environment_of, pending, plan, run_jobs
from khoailanggraph_evals.scores import score_experiment


def save(output, done):
    folder = RunFolder.of(output, done.job)
    folder.path.mkdir(parents=True)
    folder.record_file.write_text(done.model_dump_json(), "utf-8")


def test_one_repeat_of_everything_comes_before_the_next():
    experiment = Experiment.model_validate(
        {
            "question": "?",
            "cases": ["dev"],
            "repeats": 2,
            "max_steps": 1,
            "run_timeout_minutes": 1,
            "max_run_cost_usd": 1,
            "max_total_cost_usd": 1,
            "shared": {"parameters": {"max_turns": 3, "max_iterations": 1}},
            "variants": {"baseline": {}, "new": {"parameters": {"max_turns": 9}}},
        }
    )
    jobs = plan(experiment, {"rooms": case()}, CODE, uses_fake_models=False)
    assert [one.label for one in jobs] == [
        "baseline rooms #1",
        "new rooms #1",
        "baseline rooms #2",
        "new rooms #2",
    ]
    assert jobs[1].variant.parameters == {"max_turns": 9, "max_iterations": 1}


def test_a_recorded_run_is_not_done_again(tmp_path):
    save(tmp_path, record())
    assert pending(tmp_path, [job(), job(repeat=2)]) == [job(repeat=2)]


@pytest.mark.parametrize(
    ("changed", "what"),
    [
        (job(case(idea="Another.")), "the case"),
        (job(variant={"model": "m"}), "the variant"),
        (job(code={**CODE.model_dump(), "tree": "new"}), "the backend"),
    ],
)
def test_runs_of_another_input_are_not_mixed_into_an_experiment(tmp_path, changed, what):
    save(tmp_path, record())
    with pytest.raises(ValueError, match=f"recorded before {what} changed"):
        pending(tmp_path, [changed])


def test_no_run_starts_that_could_pass_the_limit():
    spending = Spending(limit=3, spent=1)
    assert spending.reserve(1.5)
    assert not spending.reserve(1)
    spending.settle(1.5, 0.2)
    assert spending.reserve(1)


def test_a_run_of_the_scripted_model_has_no_key_and_no_second_opinion(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "secret")
    of = {"variant": {"settings": {"DECISION_PROVIDER": "llm"}}}
    fake = environment_of(job(uses_fake_models=True, **of), RunFolder(tmp_path))
    assert (fake["OPENAI_API_KEY"], fake["DECISION_PROVIDER"]) == ("", "off")
    real = environment_of(job(**of), RunFolder(tmp_path))
    assert (real["OPENAI_API_KEY"], real["DECISION_PROVIDER"]) == ("secret", "llm")


def test_the_smoke_cases_walk_the_whole_workflow_with_the_scripted_model(tmp_path):
    experiment = load_experiment(EXPERIMENTS / "smoke")
    cases = load_cases(CASES)
    jobs = plan(experiment, cases, CODE, uses_fake_models=True)
    assert run_jobs(tmp_path, jobs, experiment) == 0
    scores = score_experiment(tmp_path, cases)
    assert [(run.case, run.error_code) for run in scores.runs] == [
        ("garden-plots", None),
        ("study-rooms", None),
    ]
    for run in scores.runs:
        assert run.metrics["backlog_items"]
        assert run.metrics["model_calls"]
        assert run.metrics["personas_grounded"] == 1
    assert "the numbers say nothing about quality" in summary_of("smoke", scores)
