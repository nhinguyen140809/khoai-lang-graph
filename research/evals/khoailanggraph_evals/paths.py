"""Where the parts of the evaluation lie."""

from __future__ import annotations

from pathlib import Path

EVALS = Path(__file__).resolve().parent.parent
REPOSITORY = EVALS.parent.parent
BACKEND = REPOSITORY / "backend"
CASES = EVALS / "cases"
EXPERIMENTS = EVALS / "experiments"
THRESHOLDS = EVALS / "thresholds.yaml"


def experiment_label(output: Path) -> str:
    """The name of the results in `output` outside this folder, such as the name of its database:
    the experiment folder, and `fake` after it for the results of the scripted model."""
    return str(output.relative_to(output.parents[1]) if len(output.parents) > 1 else output)
