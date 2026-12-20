"""A module stays within a size that one responsibility fills."""

from __future__ import annotations

from architecture.baseline.module_size import MODULE_LINES
from architecture.ratchet import Rule
from architecture.sources import source_files

MAX_MODULE_LINES = 400


def module_lines() -> dict[str, int]:
    """The length of every module, in lines."""
    return {source.name: len(source.text.splitlines()) for source in source_files()}


RULE = Rule(
    name="a module stays within the size limit",
    advice="split these modules by responsibility",
    baseline_name="MODULE_LINES",
    find=module_lines,
    baseline=MODULE_LINES,
    allowed=MAX_MODULE_LINES,
)
