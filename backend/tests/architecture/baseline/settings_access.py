"""Modules that still fetch settings or state by themselves, with how many times."""

AMBIENT_READS: dict[str, int] = {
    "agents.requirements_engineering.decisions": 1,
    "agents.requirements_engineering.nodes": 1,
    "features.assistant.service": 1,
    "features.runs.answering": 3,
    "features.runs.background": 2,
    "llm.factory": 1,
    "tools.research": 1,
}
