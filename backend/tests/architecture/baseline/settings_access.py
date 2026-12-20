"""Modules that still fetch settings or state by themselves, with how many times."""

AMBIENT_READS: dict[str, int] = {
    "features.runs.answering": 3,
    "features.runs.background": 2,
    "llm.factory": 1,
    "llm.registry": 1,
}
