"""Who asks a question of a checkpoint."""

from enum import StrEnum


class QuestionSource(StrEnum):
    """Who asks a question of a checkpoint: the workflow definition, or the agent of the node."""

    DEFINITION = "definition"
    AGENT = "agent"
