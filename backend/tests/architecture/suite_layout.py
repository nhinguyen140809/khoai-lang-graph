"""The tests read the code of the application and the helpers of `tests/support/`. A test file
imports no other test file: what two test files share is a helper of `support`, so that a test file
can change without breaking another one."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from functools import cache, cached_property
from typing import TYPE_CHECKING

from architecture.baseline.suite_layout import TEST_DOUBLES, TEST_IMPORTS
from architecture.interface_names import base_names, interfaces_in
from architecture.ratchet import Rule, each_once
from architecture.sources import BACKEND, source_files

if TYPE_CHECKING:
    from pathlib import Path

TESTS = BACKEND / "tests"
TEST_FILE = "test_"
# A test double of an interface: `Fake*` when it acts like the real one, `InMemory*` when it keeps
# what it is given in memory.
DOUBLE_PREFIXES = ("Fake", "InMemory")


@dataclass(frozen=True)
class SuiteFile:
    """A Python file of the tests and its module name, relative to `tests/`."""

    path: Path

    @property
    def name(self) -> str:
        return ".".join(self.path.relative_to(TESTS).with_suffix("").parts)

    @cached_property
    def tree(self) -> ast.Module:
        return ast.parse(self.path.read_text(encoding="utf-8"))


@cache
def suite_files() -> tuple[SuiteFile, ...]:
    """Every Python file of the tests, in path order."""
    return tuple(SuiteFile(path) for path in sorted(TESTS.rglob("*.py")))


def _imported_modules(tree: ast.Module) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
        elif isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
    return found


def cross_imports() -> set[str]:
    """`importer -> imported` for each test file that another test file imports."""
    return {
        f"{test.name} -> {module}"
        for test in suite_files()
        for module in _imported_modules(test.tree)
        if module.split(".")[-1].startswith(TEST_FILE) and (TESTS / f"{module}.py").is_file()
    }


def _methods(node: ast.ClassDef) -> set[str]:
    return {
        item.name
        for item in node.body
        if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef)
        and not item.name.startswith("_")
    }


def misnamed_doubles() -> set[str]:
    """`file.Class -> interface` for each class of the tests that implements an interface of the
    application, by naming it as a base or by having all its methods, and has another name."""
    interfaces = {
        node.name: _methods(node)
        for source in source_files()
        for node in interfaces_in(source.tree)
    }
    found = set()
    for test in suite_files():
        for node in ast.walk(test.tree):
            if not isinstance(node, ast.ClassDef):
                continue
            mine = sorted(
                name
                for name, methods in interfaces.items()
                if name in base_names(node) or (methods and methods <= _methods(node))
            )
            if mine and not node.name.lstrip("_").startswith(DOUBLE_PREFIXES):
                found.add(f"{test.name}.{node.name} -> {', '.join(mine)}")
    return found


IMPORTS_RULE = Rule(
    name="a test file imports no other test file",
    advice="move what these files share into tests/support",
    baseline_name="TEST_IMPORTS",
    find=lambda: each_once(cross_imports()),
    baseline=each_once(TEST_IMPORTS),
)

DOUBLES_RULE = Rule(
    name="a test double is named Fake or InMemory",
    advice="start these names with Fake, or InMemory for a double that keeps what it is given",
    baseline_name="TEST_DOUBLES",
    find=lambda: each_once(misnamed_doubles()),
    baseline=each_once(TEST_DOUBLES),
)
