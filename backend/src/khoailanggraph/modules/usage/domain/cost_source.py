"""Where a cost of models comes from."""

from __future__ import annotations

from enum import StrEnum


class CostSource(StrEnum):
    """What a cost was paid for: a step of a run, whose id the entry keeps, or a reply of the
    assistant to a message, whose id the entry keeps."""

    RUN_STEP = "run_step"
    ASSISTANT_REPLY = "assistant_reply"
