"""Modules that still fetch settings or state by themselves, with how many times."""

AMBIENT_READS: dict[str, int] = {
    "features.artifacts.router": 1,
    "features.projects.validation": 1,
}
