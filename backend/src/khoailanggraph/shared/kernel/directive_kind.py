"""What a directive asks of the node it is for: the workflow issues a directive, and the runs keep
and show it."""

from enum import StrEnum


class DirectiveKind(StrEnum):
    """What a directive asks of the node it is for."""

    # Redo the output of the node with the instruction.
    REWORK = "rework"
    # Do the work that the intent router read in a message.
    INTENT = "intent"
