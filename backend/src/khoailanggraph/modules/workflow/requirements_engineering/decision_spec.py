"""The question that the decision layer answers, as the layer and its prompt read it."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

DecisionKind = Literal["noul", "choice"]


class DecisionSpec(BaseModel):
    """One question the decision layer answers."""

    name: str
    kind: DecisionKind
    criteria: str | None = None
    options: list[dict[str, Any]] | None = None
    default: Any = None
