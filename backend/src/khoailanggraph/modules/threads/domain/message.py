"""The closed sets of a message of a thread."""

from enum import StrEnum


class MessageAuthor(StrEnum):
    """Who wrote a message of a thread."""

    USER = "user"
    AGENT = "agent"
    SYSTEM = "system"


class MessageDelivery(StrEnum):
    """What became of a message of the user: it started a run, waits for the open run, was
    read by a step, or the run ended before a step read it."""

    STARTED_RUN = "started_run"
    PENDING = "pending"
    DELIVERED = "delivered"
    UNDELIVERED = "undelivered"
