"""The question that the decision layer answers, as the layer and its prompt read it."""

from __future__ import annotations

from typing import Literal, NotRequired, TypedDict

from pydantic import BaseModel

DecisionKind = Literal["noul", "choice"]
# The answer to a question: yes or no for a `noul`, the value of an option for a `choice`.
type DecisionValue = bool | str


class DecisionOption(TypedDict):
    """An option of a `choice` question: its value, and what it means when that is not plain."""

    value: str
    what: NotRequired[str]


class DecisionSpec(BaseModel):
    """One question the decision layer answers."""

    name: str
    kind: DecisionKind
    criteria: str | None = None
    options: list[DecisionOption] | None = None
    default: DecisionValue | None = None
