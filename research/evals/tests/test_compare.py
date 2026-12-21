"""A change is kept only when its target is better by more than the noise and nothing is worse."""

from __future__ import annotations

import pytest
from builders import score
from khoailanggraph_evals.compare import Thresholds, Verdict, compare, reasons_against
from khoailanggraph_evals.scores import estimate

THRESHOLDS = Thresholds.model_validate(
    {
        "noise_factor": {"target": 2, "others": 3},
        "min_change": {"needs_quoted": 0.05},
        "allowed_increase": {"cost_usd": 0.2},
    }
)
TARGET = "needs_quoted"


def runs(quoted: list[float], cost: float = 1.0, case: str = "a"):
    return [
        score(case, repeat, needs_quoted=value, cost_usd=cost)
        for repeat, value in enumerate(quoted)
    ]


def decide(baseline, candidate):
    comparison = compare(baseline, candidate, THRESHOLDS, TARGET)
    verdicts = {row.metric.name: row.verdict for row in comparison.rows}
    return verdicts, reasons_against(comparison, TARGET)


def test_each_case_counts_once_in_the_mean():
    found = estimate([*runs([1, 1, 1]), *runs([0], case="b")], TARGET)
    assert found is not None
    assert (found.mean, found.spread, found.cases) == (0.5, 0, 2)


def test_a_clear_gain_at_the_same_cost_is_kept():
    verdicts, reasons = decide(runs([0.5, 0.52, 0.48]), runs([0.8, 0.82, 0.78]))
    assert verdicts[TARGET] is Verdict.BETTER
    assert reasons == []


def test_a_gain_inside_the_noise_is_not_a_gain():
    verdicts, reasons = decide(runs([0.2, 0.5, 0.8]), runs([0.4, 0.6, 0.9]))
    assert verdicts[TARGET] is Verdict.SAME
    assert reasons


def test_a_gain_that_is_too_small_to_matter_is_not_a_gain():
    verdicts, _ = decide(runs([0.5, 0.5]), runs([0.54, 0.54]))
    assert verdicts[TARGET] is Verdict.SAME


@pytest.mark.parametrize(("cost", "verdict"), [(1.15, Verdict.SAME), (1.3, Verdict.WORSE)])
def test_a_resource_may_grow_by_the_allowed_part(cost, verdict):
    verdicts, reasons = decide(runs([0.5, 0.5]), runs([0.8, 0.8], cost))
    assert verdicts["cost_usd"] is verdict
    assert bool(reasons) is (verdict is Verdict.WORSE)


def test_one_run_of_each_case_decides_nothing():
    verdicts, reasons = decide(runs([0.5]), runs([0.9]))
    assert verdicts[TARGET] is Verdict.UNKNOWN
    assert reasons


def test_only_the_cases_with_the_same_input_are_compared():
    comparison = compare(
        [*runs([0.5, 0.5]), *runs([0, 0], case="b")], runs([0.5, 0.5]), THRESHOLDS, TARGET
    )
    assert (comparison.cases, comparison.left_out) == (["a"], ["b"])
    assert comparison.rows[0].baseline.mean == 0.5


@pytest.mark.parametrize("target", ["nothing", "steps"])
def test_a_target_that_a_change_cannot_improve_is_refused(target):
    with pytest.raises(ValueError, match="not a metric that a change can improve"):
        compare(runs([1, 1]), runs([1, 1]), THRESHOLDS, target)
