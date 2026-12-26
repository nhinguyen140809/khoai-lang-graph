"""How the user answers a question of a checkpoint."""

from enum import StrEnum


class QuestionType(StrEnum):
    """How the user answers a question: one choice, several choices, a text or a number."""

    SINGLE_SELECT = "single_select"
    MULTI_SELECT = "multi_select"
    FREE_TEXT = "free_text"
    NUMBER = "number"
