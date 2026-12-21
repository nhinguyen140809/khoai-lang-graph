"""One thing that is wrong with the output of a model, in the terms of whoever has to correct it."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ValidationIssue:
    """What is wrong, where, and what was given there."""

    reason: str
    # The field, such as `items[2].topic`; empty when the issue is the whole output.
    path: str = ""
    given: str | None = None
    # The allowed value that reads like the given one.
    closest: str | None = None
