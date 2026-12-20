"""The rubric that the human raters and the judge use."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

RUBRIC = Path(__file__).resolve().parents[2] / "config/rubric.yaml"


@lru_cache
def load_rubric() -> dict[str, list[dict[str, Any]]]:
    return yaml.safe_load(RUBRIC.read_text(encoding="utf-8"))
