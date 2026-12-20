"""Writes the scores and a comparison as Markdown."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph_evals.metrics import METRICS
from khoailanggraph_evals.scores import estimate, missed_counts

if TYPE_CHECKING:
    from khoailanggraph_evals.compare import Comparison
    from khoailanggraph_evals.scores import Estimate, RunScore, Scores

SUMMARY_FILE = "summary.md"
# The digits of a number; a large one needs none after the point.
LARGE = 100
EMPTY = "-"


def _number(value: float | None) -> str:
    if value is None:
        return EMPTY
    return f"{value:,.0f}" if abs(value) >= LARGE else f"{value:.3g}"


def _cell(found: Estimate | None) -> str:
    if found is None:
        return EMPTY
    return f"{_number(found.mean)} +/- {_number(found.spread)}"


def _table(head: list[str], rows: list[list[str]]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def _metrics_table(by_variant: dict[str, list[RunScore]]) -> str:
    rows = [
        [
            f"`{metric.name}`",
            *(_cell(estimate(runs, metric.name)) for runs in by_variant.values()),
            metric.role.value,
            metric.meaning,
        ]
        for metric in METRICS
    ]
    return _table(["Metric", *by_variant, "Reading", "Meaning"], rows)


def _missed_table(by_variant: dict[str, list[RunScore]]) -> str:
    counts = {name: missed_counts(runs) for name, runs in by_variant.items()}
    keys = sorted({key for of_variant in counts.values() for key in of_variant})
    if not keys:
        return "None."
    rows = []
    for case, name in keys:
        cells = [
            f"{counts[variant].get((case, name), 0)} of {sum(run.case == case for run in runs)}"
            for variant, runs in by_variant.items()
        ]
        rows.append([case, name, *cells])
    return _table(["Case", "Expectation", *by_variant], rows)


def _failed_table(scores: Scores) -> str:
    rows = [
        [run.variant, run.case, str(run.repeat), f"`{run.error_code}`"]
        for run in scores.runs
        if run.error_code is not None
    ]
    return _table(["Variant", "Case", "Repeat", "Error"], rows) if rows else "None."


def summary_of(title: str, scores: Scores) -> str:
    """The scores of an experiment as a page."""
    by_variant = {name: scores.of_variant(name) for name in scores.variants()}
    code = scores.code
    cases = len({run.case for run in scores.runs})
    notes = [
        f"- Runs: {len(scores.runs)}, of {cases} cases",
        f"- Code: commit `{code.commit}`" + (" with uncommitted changes" if code.is_dirty else ""),
    ]
    if scores.uses_fake_models:
        notes.append("- The scripted model answered: the numbers say nothing about quality.")
    return "\n\n".join(
        [
            f"# {title}",
            "\n".join(notes),
            "This page is written by `score`; do not edit it.",
            "## Metrics",
            "The mean over the cases, +/- the standard deviation between the repeats of one case.",
            _metrics_table(by_variant),
            "## Missed expectations",
            "The number of runs that missed each one.",
            _missed_table(by_variant),
            "## Failed runs",
            _failed_table(scores) + "\n",
        ]
    )


def comparison_text(comparison: Comparison, target: str, reasons: list[str]) -> str:
    """The comparison as a table with the decision below it."""
    rows = [
        [
            f"`{row.metric.name}`" + (" (target)" if row.metric.name == target else ""),
            _number(row.baseline.mean),
            _number(row.candidate.mean),
            f"{'+' if row.change >= 0 else ''}{_number(row.change)}",
            _number(row.limit),
            row.verdict.value,
        ]
        for row in comparison.rows
    ]
    parts = [
        _table(["Metric", "Baseline", "Candidate", "Change", "Limit", "Verdict"], rows),
        f"Compared on {len(comparison.cases)} cases: {', '.join(comparison.cases)}.",
    ]
    if comparison.left_out:
        left_out = ", ".join(comparison.left_out)
        parts.append(f"Left out, because only one side has the case in this form: {left_out}.")
    decision = "Keep the change." if not reasons else f"Do not keep it yet: {'; '.join(reasons)}."
    return "\n\n".join([*parts, decision])
