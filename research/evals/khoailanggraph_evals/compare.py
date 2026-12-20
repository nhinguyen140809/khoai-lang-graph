"""Compares a variant with the baseline and says whether the change is worth keeping.

Both ran the same cases. A difference counts only when it is larger than what the repeats of one
case differ by anyway, and larger than the smallest change that matters."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from pydantic import Field

from khoailanggraph_evals.metrics import BY_NAME, METRICS, Role
from khoailanggraph_evals.model import DataModel
from khoailanggraph_evals.scores import estimate

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph_evals.metrics import Metric
    from khoailanggraph_evals.scores import Estimate, RunScore

EXPECTATIONS = "expectations_met"


class NoiseFactor(DataModel):
    """How many standard errors a difference must exceed."""

    # The metric that the change is to improve.
    target: float = Field(gt=0)
    # Every other metric. It is higher: of many metrics, one is far off by chance more easily.
    others: float = Field(gt=0)


class Thresholds(DataModel):
    """The content of `thresholds.yaml`."""

    noise_factor: NoiseFactor
    # The smallest change that matters, by metric.
    min_change: dict[str, float]
    # How much more of a resource a change may use, as a ratio of the baseline.
    allowed_increase: dict[str, float]


class Verdict(StrEnum):
    """What a difference means."""

    BETTER = "better"
    WORSE = "worse"
    SAME = "no clear change"
    UNKNOWN = "not repeated enough"
    INFORMATION = "-"


@dataclass(frozen=True)
class Row:
    """One metric of the comparison."""

    metric: Metric
    baseline: Estimate
    candidate: Estimate
    verdict: Verdict
    # The difference from which on the verdict would not be `SAME`.
    limit: float | None

    @property
    def change(self) -> float:
        """The candidate less the baseline."""
        return self.candidate.mean - self.baseline.mean


@dataclass(frozen=True)
class Comparison:
    """The rows, and the cases that could not be compared."""

    rows: list[Row]
    cases: list[str]
    left_out: list[str]


def _row(
    metric: Metric, pair: tuple[Estimate, Estimate], thresholds: Thresholds, *, is_target: bool
) -> Row:
    baseline, candidate = pair
    if metric.role is Role.INFORMATION:
        return Row(metric, baseline, candidate, Verdict.INFORMATION, None)
    if baseline.error is None or candidate.error is None:
        return Row(metric, baseline, candidate, Verdict.UNKNOWN, None)
    factor = thresholds.noise_factor.target if is_target else thresholds.noise_factor.others
    noise = factor * math.hypot(baseline.error, candidate.error)
    if metric.role is Role.RESOURCE:
        matters = thresholds.allowed_increase.get(metric.name, 0) * baseline.mean
    else:
        matters = thresholds.min_change.get(metric.name, 0)
    limit = max(noise, matters)
    change = candidate.mean - baseline.mean
    gain = change if metric.role is Role.HIGHER_IS_BETTER else -change
    verdict = Verdict.SAME
    if gain > limit:
        verdict = Verdict.BETTER
    elif gain < -limit:
        verdict = Verdict.WORSE
    return Row(metric, baseline, candidate, verdict, limit)


def compare(
    baseline: Sequence[RunScore],
    candidate: Sequence[RunScore],
    thresholds: Thresholds,
    target: str,
) -> Comparison:
    """Compare two variants on the cases whose input is the same in both."""
    if target not in BY_NAME or BY_NAME[target].role is Role.INFORMATION:
        msg = f"{target!r} is not a metric that a change can improve"
        raise ValueError(msg)
    inputs = [{run.case: run.input_digest for run in runs} for runs in (baseline, candidate)]
    checks = [{run.case: run.expect_digest for run in runs} for runs in (baseline, candidate)]
    every = sorted(inputs[0] | inputs[1])
    same = [case for case in every if inputs[0].get(case) == inputs[1].get(case)]
    if not same:
        msg = "the two experiments have no case in common"
        raise ValueError(msg)
    rows = []
    for metric in METRICS:
        # Other expectations give another score to the same result.
        usable = [
            case
            for case in same
            if metric.name != EXPECTATIONS or checks[0][case] == checks[1][case]
        ]
        sides = [[run for run in runs if run.case in usable] for runs in (baseline, candidate)]
        first, second = (estimate(side, metric.name) for side in sides)
        if first is not None and second is not None:
            is_target = metric.name == target
            rows.append(_row(metric, (first, second), thresholds, is_target=is_target))
    return Comparison(rows, same, [case for case in every if case not in same])


def reasons_against(comparison: Comparison, target: str) -> list[str]:
    """Why the change should not be kept as it is; none when it should."""
    verdicts = {row.metric.name: row.verdict for row in comparison.rows}
    reasons = [f"{name} is worse" for name, verdict in verdicts.items() if verdict is Verdict.WORSE]
    reached = verdicts.get(target)
    if reached is None:
        reasons.append(f"{target} was not measured in both")
    elif reached not in {Verdict.BETTER, Verdict.WORSE}:
        reasons.append(f"{target}: {reached}")
    return reasons
