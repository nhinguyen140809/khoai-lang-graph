"""What one message came to in the assistant."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from khoailanggraph.modules.assistant.application.answers import AssistantDecision
    from khoailanggraph.modules.assistant.application.read_log import ReadLog
    from khoailanggraph.modules.threads import ThreadMessage
    from khoailanggraph.modules.usage import UsageTotals


@dataclass(frozen=True)
class AssistantOutcome:
    """What the message came to, and what finding out cost."""

    decision: AssistantDecision
    model_id: str
    usage: UsageTotals
    # What the reads looked at: the references of the answer.
    reads: ReadLog
    # The messages that came while the assistant worked and that it read in a later step.
    arrived: tuple[ThreadMessage, ...] = ()
