"""How much of each section of its prompt a role reads, as the workflow definition says it."""

from dataclasses import dataclass
from enum import StrEnum


class OverflowKind(StrEnum):
    """What becomes of a section that takes more than its budget."""

    # The step stops: the role cannot do without any part of it.
    REFUSE = "refuse"
    # The last entries are kept, below a line that says how many earlier ones are left out.
    LATEST = "latest"
    # The entries are replaced by a list of their titles and keys, which the role reads with its
    # tools; only for a role that works with tools.
    INDEX = "index"


@dataclass(frozen=True)
class SectionBudget:
    """The most estimated tokens of one section of the prompt of a role, and what to do above it.
    `section` is the placeholder of the prompt that the section fills."""

    section: str
    budget_tokens: int
    overflow: OverflowKind

    def __post_init__(self) -> None:
        if self.budget_tokens <= 0:
            msg = f"the budget of the section '{self.section}' is above 0 tokens"
            raise ValueError(msg)
