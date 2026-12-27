"""What one step of the workflow did, as whoever runs the steps reads it."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from khoailanggraph.modules.artifacts.domain.change_sets.change_set import ChangeSet
    from khoailanggraph.modules.workflow.application.ports import SummaryScope
    from khoailanggraph.shared.agents.memory import MemorySummaryRecord
    from khoailanggraph.shared.kernel.step_recap import StepRecap
    from khoailanggraph.shared.kernel.step_status import StepStatus

# A short note of a step to the user, with a `kind` and a `text`.
type Note = Mapping[str, str]
# Sends notes at once, in the order written.
type NoteStream = Callable[[Sequence[Note]], None]


@dataclass(frozen=True)
class ConversationSummary:
    """A summary that a step made of a conversation it reads, with the model and the version of
    the prompt that wrote it; it is saved with the step."""

    scope: SummaryScope
    summary: MemorySummaryRecord
    model_id: str
    prompt_version: int


@dataclass(frozen=True)
class StepResult:
    """What one step did.

    `state_update` holds only what the graph needs to go on. The changes, the reports and the
    notes are for whoever runs the step: it saves the changes and posts the reports when the step
    succeeded. A step reports more than once when its agent asked something before it wrote.
    """

    status: StepStatus
    state_update: Mapping[str, object]
    changes: ChangeSet
    reports: Sequence[str]
    notes: Sequence[Note]
    # The directives that the step was the first of its node to receive.
    directives: Sequence[str] = ()
    # What a step that succeeded did, for the steps after it; None for a step that writes nothing.
    recap: StepRecap | None = None
    # The summaries that the step made of the conversations it reads.
    summaries: Sequence[ConversationSummary] = ()
