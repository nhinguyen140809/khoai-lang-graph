"""What a role remembers of the earlier steps, and what it leaves for the steps after it, as the
workflow definition says it."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from khoailanggraph.shared.agents.memory import ConversationRules
from khoailanggraph.shared.kernel.step_recap import AgentNote
from khoailanggraph.shared.texts.plain_text import shorten


class RecapScope(StrEnum):
    """Whose earlier steps a role reads the recaps of."""

    # Its own steps only.
    OWN = "own"
    # Its own steps, and those of the roles upstream of it, which write the kinds it reads.
    UPSTREAM = "upstream"
    # Every step of the run.
    RUN = "run"


@dataclass(frozen=True)
class AgentNoteLimits:
    """How many notes the agent of a role leaves for the later steps, and how long each may be.
    No note is kept by default."""

    max_notes: int = 0
    max_chars: int = 0

    def __post_init__(self) -> None:
        if self.max_notes < 0 or self.max_chars < 0:
            msg = "a role keeps no fewer than 0 notes of no fewer than 0 characters"
            raise ValueError(msg)

    def kept(self, notes: Sequence[AgentNote]) -> tuple[AgentNote, ...]:
        """The first notes that are not empty, each shortened at a word to the limit."""
        written = [note for note in notes if note.text.strip()]
        return tuple(
            AgentNote(note.kind, shorten(note.text.strip(), self.max_chars))
            for note in written[: self.max_notes]
        )


@dataclass(frozen=True)
class SummaryRules:
    """When the older part of what a role reads is summed up, and which version of the summary
    prompt writes the summary."""

    conversation: ConversationRules
    prompt_version: int

    def __post_init__(self) -> None:
        if self.prompt_version < 1:
            msg = "the version of a summary prompt is at least 1"
            raise ValueError(msg)


@dataclass(frozen=True)
class RoleMemory:
    """Whose recaps a role reads in its run, of how many earlier runs of the project it reads its
    own recaps, the notes its agent leaves for the steps after it, and when the older recaps it
    reads are summed up (never, by default)."""

    recap_scope: RecapScope = RecapScope.OWN
    previous_runs: int = 1
    agent_notes: AgentNoteLimits = field(default_factory=AgentNoteLimits)
    recap_summary: SummaryRules | None = None

    def __post_init__(self) -> None:
        if self.previous_runs < 0:
            msg = "a role reads the recaps of no fewer than 0 earlier runs"
            raise ValueError(msg)
