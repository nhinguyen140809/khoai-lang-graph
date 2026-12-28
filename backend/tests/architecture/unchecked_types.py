"""The type checker checks every value: no `Any`, `cast` or `type: ignore` is added."""

from __future__ import annotations

import ast
import re

from architecture.baseline.unchecked_types import LOOSE_TYPES
from architecture.ratchet import Rule
from architecture.sources import source_files

TYPE_IGNORE = re.compile(r"#\s*type:\s*ignore")
# The one module that names the places where a type is open on purpose, each under a name.
OPEN_TYPES_MODULE = "shared.types.open_types"


def explicit_any(tree: ast.Module) -> int:
    """How many times the module names `Any`."""
    return sum(
        1
        for node in ast.walk(tree)
        if (isinstance(node, ast.Name) and node.id == "Any")
        or (isinstance(node, ast.Attribute) and node.attr == "Any")
    )


def _casts(tree: ast.Module) -> int:
    return sum(
        1
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and (
            (isinstance(node.func, ast.Name) and node.func.id == "cast")
            or (isinstance(node.func, ast.Attribute) and node.func.attr == "cast")
        )
    )


def loose_types() -> dict[str, int]:
    """For each module, the places the type checker trusts without checking."""
    return {
        source.name: explicit_any(source.tree)
        + _casts(source.tree)
        + len(TYPE_IGNORE.findall(source.text))
        for source in source_files()
        if source.name != OPEN_TYPES_MODULE
    }


RULE = Rule(
    name="no unchecked type is added",
    advice="give these a named type instead of Any, cast or type: ignore",
    baseline_name="LOOSE_TYPES",
    find=loose_types,
    baseline=LOOSE_TYPES,
)
