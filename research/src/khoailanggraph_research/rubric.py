"""The rubric that the human raters and the judge use."""

from __future__ import annotations

import random
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

SEED = 2026
SAMPLE = 10
LEVELS = {
    "package": "package",
    "requirement": "requirement",
    "user_story": "user story",
    "personas": "personas and interviews",
}
RUBRIC = Path(__file__).resolve().parents[2] / "config/rubric.yaml"


@lru_cache
def load_rubric() -> dict[str, list[dict[str, Any]]]:
    return yaml.safe_load(RUBRIC.read_text(encoding="utf-8"))


def sample_numbers(run: str, prefix: str, count: int) -> list[int]:
    """The numbers of the requirements or stories of a run that are rated. The judge rates the
    same ones as the people, so their scores can be compared."""
    rng = random.Random(f"{SEED}:{run}:{prefix}")  # noqa: S311 - a repeatable choice
    return sorted(rng.sample(range(1, count + 1), min(SAMPLE, count)))
