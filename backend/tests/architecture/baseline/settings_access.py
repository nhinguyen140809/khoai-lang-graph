"""Modules that still fetch settings or state by themselves, with how many times."""

AMBIENT_READS: dict[str, int] = {
    "agents.requirements_engineering.decisions": 1,
    "features.artifacts.router": 1,
    "features.projects.validation": 1,
    "features.runs.answering": 3,
    "features.runs.background": 2,
    "llm.factory": 7,
    "llm.usage": 1,
}
