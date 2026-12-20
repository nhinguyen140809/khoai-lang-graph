"""The modules that the mypy configuration lets write `Any` are exactly those that still do, so
the exception ends when the last `Any` of a module goes."""

from __future__ import annotations

import tomllib

from architecture.ratchet import Rule, each_once
from architecture.sources import PYPROJECT, short, source_files
from architecture.unchecked_types import explicit_any


def any_allowed_modules() -> set[str]:
    """The modules the mypy configuration lets write `Any`."""
    config = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    return {
        short(module)
        for override in config["tool"]["mypy"]["overrides"]
        if override.get("disallow_any_explicit") is False
        for module in override["module"]
    }


def modules_writing_any() -> set[str]:
    return {source.name for source in source_files() if explicit_any(source.tree)}


def unused_any_overrides() -> dict[str, int]:
    """The modules the mypy configuration lets write `Any` that no longer write it."""
    return each_once(any_allowed_modules() - modules_writing_any())


RULE = Rule(
    name="a module allowed to write Any still does",
    advice="remove these modules from the mypy override that allows Any",
    find=unused_any_overrides,
)
