"""The conversation that a role holds, as the workflow definition says it: its turns are
remembered by the conversation, not by the recaps of the steps."""

from dataclasses import dataclass

from khoailanggraph.modules.workflow.domain.role_memory import SummaryRules
from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind


@dataclass(frozen=True)
class RoleConversation:
    """The conversation that the steps of a role take turns in, and when its older turns are
    summed up."""

    kind: MemoryScopeKind
    summary: SummaryRules

    def __post_init__(self) -> None:
        if self.kind is MemoryScopeKind.ROLE_RUN:
            msg = "the recaps of a role are no conversation that the role takes turns in"
            raise ValueError(msg)
