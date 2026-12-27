"""Where a cost of models comes from."""

from __future__ import annotations

from enum import StrEnum


class CostSource(StrEnum):
    """What a cost was paid for, with the id that the entry keeps: a step of a run, a reply of the
    assistant to a message, or a summary of a long conversation that no step made."""

    RUN_STEP = "run_step"
    ASSISTANT_REPLY = "assistant_reply"
    MEMORY_SUMMARY = "memory_summary"
