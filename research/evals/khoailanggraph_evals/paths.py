"""Where the parts of the evaluation lie."""

from __future__ import annotations

from pathlib import Path

EVALS = Path(__file__).resolve().parent.parent
REPOSITORY = EVALS.parent.parent
BACKEND = REPOSITORY / "backend"
CASES = EVALS / "cases"
EXPERIMENTS = EVALS / "experiments"
THRESHOLDS = EVALS / "thresholds.yaml"
