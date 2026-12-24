"""What the user does at a checkpoint of the workflow."""

from enum import StrEnum


class CheckpointPurpose(StrEnum):
    """What the user does at a checkpoint: review documents, or answer the questions of an agent."""

    REVIEW = "review"
    ASK = "ask"
