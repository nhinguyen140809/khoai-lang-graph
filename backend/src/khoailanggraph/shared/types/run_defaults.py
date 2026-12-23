"""The settings that a new run takes when its request leaves them out."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True, kw_only=True)
class RunDefaults:
    """The settings of a new run that a user or a project set; None means not set."""

    review_checkpoints: list[str] | None = None
    max_steps: int | None = None
    max_cost_usd: float | None = None
    parameters: dict[str, object] | None = None
