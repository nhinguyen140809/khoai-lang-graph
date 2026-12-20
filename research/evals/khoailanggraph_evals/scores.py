"""The scores of an experiment: the metrics of each run, and their means for each variant.

`scores.json` is small, so it is kept in the repository while the raw results are not; a later
experiment is compared with it on any machine."""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import fmean, variance
from typing import TYPE_CHECKING

from khoailanggraph_evals.expectations import missed
from khoailanggraph_evals.metrics import RunData, measure
from khoailanggraph_evals.model import DataModel
from khoailanggraph_evals.records import CodeVersion, recorded_runs

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence
    from pathlib import Path

    from khoailanggraph_evals.cases import Case
    from khoailanggraph_evals.records import Record, RunFolder

SCORES_FILE = "scores.json"
# A variance needs two values.
MIN_REPEATS = 2


class RunScore(DataModel):
    """The metrics of one run."""

    variant: str
    case: str
    repeat: int
    input_digest: str
    expect_digest: str
    error_code: str | None
    missed: tuple[str, ...]
    metrics: dict[str, float | None]


class Scores(DataModel):
    """The content of `scores.json`."""

    code: CodeVersion
    uses_fake_models: bool
    runs: tuple[RunScore, ...]

    def of_variant(self, name: str) -> list[RunScore]:
        """The runs of one variant."""
        return [run for run in self.runs if run.variant == name]

    def variants(self) -> list[str]:
        """The names of the variants, in the order of the runs."""
        return list(dict.fromkeys(run.variant for run in self.runs))


def _score(folder: RunFolder, record: Record, cases: Mapping[str, Case]) -> RunScore:
    ran = record.job.case
    # The expectations of today count, so they can be improved without running the case again; but
    # not when the case has become another one.
    now = cases.get(ran.id, ran)
    case = now if now.input_digest == ran.input_digest else ran
    project = folder.project()
    data = RunData(case=case, record=record, project=project, spans=folder.spans())
    return RunScore(
        variant=record.job.variant_name,
        case=case.id,
        repeat=record.job.repeat,
        input_digest=case.input_digest,
        expect_digest=case.expect_digest,
        error_code=record.error.code if record.error else None,
        missed=tuple(missed(case, project)),
        metrics=measure(data),
    )


def score_experiment(folder: Path, cases: Mapping[str, Case]) -> Scores:
    """Score every recorded run of the experiment."""
    runs = list(recorded_runs(folder))
    if not runs:
        msg = f"{folder}: no run has ended"
        raise ValueError(msg)
    job = runs[0][1].job
    return Scores(
        code=job.code,
        uses_fake_models=job.uses_fake_models,
        runs=tuple(_score(run, record, cases) for run, record in runs),
    )


def load_scores(folder: Path) -> Scores:
    """The scores that were written for an experiment."""
    path = folder / SCORES_FILE
    if not path.exists():
        msg = f"{folder.name} has no scores yet: run it first"
        raise ValueError(msg)
    return Scores.model_validate_json(path.read_text("utf-8"))


@dataclass(frozen=True)
class Estimate:
    """The mean of a metric over the cases, each case counting once whatever its repeats."""

    mean: float
    # How far the repeats of one case lie from each other (standard deviation), and how far the
    # mean may be off because of it (standard error); None when no case was repeated.
    spread: float | None
    error: float | None
    cases: int


def estimate(runs: Iterable[RunScore], metric: str) -> Estimate | None:
    """The mean of a metric, or None when no run has a value."""
    values: dict[str, list[float]] = {}
    for run in runs:
        value = run.metrics.get(metric)
        if value is not None:
            values.setdefault(run.case, []).append(value)
    if not values:
        return None
    mean = fmean(fmean(of_case) for of_case in values.values())
    repeated = [of_case for of_case in values.values() if len(of_case) >= MIN_REPEATS]
    if not repeated:
        return Estimate(mean, None, None, len(values))
    # One variance for all cases: a few repeats of one case say too little about it.
    pooled = fmean(variance(of_case) for of_case in repeated)
    error = math.sqrt(sum(pooled / len(of_case) for of_case in values.values())) / len(values)
    return Estimate(mean, math.sqrt(pooled), error, len(values))


def missed_counts(runs: Sequence[RunScore]) -> dict[tuple[str, str], int]:
    """How many runs missed each expectation, by the case and the name."""
    counts: dict[tuple[str, str], int] = {}
    for run in runs:
        for name in run.missed:
            counts[run.case, name] = counts.get((run.case, name), 0) + 1
    return counts
