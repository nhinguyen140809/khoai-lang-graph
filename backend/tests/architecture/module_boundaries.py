"""A module is imported through its package, the names its `__init__` exports, never through
its files."""

from __future__ import annotations

import ast

from architecture.baseline.module_boundaries import INTERNAL_IMPORTS
from architecture.ratchet import Rule, each_once
from architecture.sources import PACKAGE, is_module, short, source_files

# Packages whose direct children are modules with a public API. The modules of `modules/` keep
# their boundaries with the protected contracts of import-linter.
MODULE_PARENTS = ("khoailanggraph.features",)


def _imported_modules(tree: ast.Module) -> set[str]:
    """Absolute imports of the package, each resolved to the module it loads."""
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                dotted = f"{node.module}.{alias.name}"
                imported.add(dotted if is_module(dotted) else node.module)
    return {name for name in imported if name.startswith(f"{PACKAGE}.")}


def _owning_module(dotted: str) -> str | None:
    for parent in MODULE_PARENTS:
        if dotted.startswith(f"{parent}."):
            child = dotted.removeprefix(f"{parent}.").split(".")[0]
            return f"{parent}.{child}"
    return None


def internal_imports() -> set[str]:
    """`importer -> imported` for each import into the files of another module."""
    found = set()
    for source in source_files():
        # The composition root may import the inside of every module.
        if source.module.startswith(f"{PACKAGE}.composition."):
            continue
        mine = _owning_module(source.module)
        for imported in _imported_modules(source.tree):
            target = _owning_module(imported)
            if target is not None and target not in (mine, imported):
                found.add(f"{source.name} -> {short(imported)}")
    return found


RULE = Rule(
    name="a module is imported only through its package",
    advice="import the public API of the module (its package) instead",
    baseline_name="INTERNAL_IMPORTS",
    find=lambda: each_once(internal_imports()),
    baseline=each_once(INTERNAL_IMPORTS),
)
