"""The scenarios of the evaluation and the input that every method receives.

A method sees the title, the idea, the context, the constraints, the goals and the scope. The
expected stakeholder types, the ambiguity, the risks, the known unknowns and the evidence of a
scenario are used for scoring only and never reach a method.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

DATASET = Path(__file__).resolve().parents[2] / "datasets/scenarios/v1/scenarios.yaml"

RULES = (
    "Explicit constraints come before optional features.",
    "A business policy or a target number that this input does not give is written as an open "
    "question or as a stated assumption, never as a fact.",
)


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    brief: str
    """The one text every method receives."""
    scoring: dict[str, Any]
    """What only the scoring reads."""


def _block(name: str, values: Any) -> str:
    if isinstance(values, str):
        return f"{name}: {values.strip()}"
    return "\n".join([f"{name}:", *(f"- {value}" for value in values)])


def _scenario(raw: dict[str, Any]) -> Scenario:
    brief = "\n\n".join(
        [
            _block("Title", raw["title"]),
            _block("Product idea", raw["intent"]),
            _block("Context", raw["context"]),
            _block("Constraints", raw["constraints"]),
            _block("Goals", raw["goals"]),
            _block("In scope", raw["in_scope"]),
            _block("Out of scope", raw["out_of_scope"]),
            _block("Rules", RULES),
        ]
    )
    scoring_fields = ("stakeholders", "ambiguity_level", "risk_profile", "known_unknowns")
    return Scenario(
        id=raw["id"],
        title=raw["title"],
        brief=brief,
        scoring={name: raw.get(name) for name in (*scoring_fields, "evidence")},
    )


def load_scenarios(path: Path = DATASET) -> dict[str, Scenario]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {raw["id"]: _scenario(raw) for raw in data["scenarios"]}
