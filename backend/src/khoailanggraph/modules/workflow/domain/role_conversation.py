"""The conversation that a role holds, as the workflow definition says it: its turns are
remembered by the conversation, not by the recaps of the steps."""

from dataclasses import dataclass
from enum import StrEnum


class ConversationKind(StrEnum):
    """What a conversation of a role is."""

    # The turns of one interview of a persona.
    INTERVIEW = "interview"


@dataclass(frozen=True)
class RoleConversation:
    """The conversation that the steps of a role take turns in."""

    kind: ConversationKind
