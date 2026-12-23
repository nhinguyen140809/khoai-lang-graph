"""The shape of run defaults in a request and in a response, for the routes that read or write
them."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class RunDefaultsSchema(BaseModel):
    """Any subset of the settings of a new run; null means not set."""

    model_config = ConfigDict(extra="forbid")

    review_checkpoints: list[str] | None = None
    max_steps: int | None = None
    max_cost_usd: float | None = None
    parameters: dict[str, object] | None = None
