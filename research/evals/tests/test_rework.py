"""A case with a decision and a message: both reach the run."""

from __future__ import annotations

from builders import CODE
from khoailanggraph_evals.cases import load_cases
from khoailanggraph_evals.experiment import load_experiment
from khoailanggraph_evals.paths import CASES, EXPERIMENTS
from khoailanggraph_evals.records import RunFolder
from khoailanggraph_evals.runner import plan, run_job


def test_the_decision_and_the_message_of_the_case_are_sent(tmp_path):
    experiment = load_experiment(EXPERIMENTS / "smoke").model_copy(
        update={"cases": ("workshop-new-limit",)}
    )
    (job,) = plan(experiment, load_cases(CASES), CODE, uses_fake_models=True)
    record = run_job(tmp_path, job, experiment.run_timeout_minutes)
    assert record is not None
    assert record.error is None
    first = record.reviews[0]
    assert (first["checkpoint"], first["option"]) == ("checkpoint_spec", "not_ok")
    assert len(RunFolder.of(tmp_path, job).project()["runs"]) == 2
