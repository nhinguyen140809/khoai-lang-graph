"""The files of the tests follow the naming of the test layout: a test file starts with `test_`,
a table of cases ends with `_cases` and is read by a test, and a helper never looks like a test."""

from __future__ import annotations

import ast
from pathlib import Path

TESTS = Path(__file__).parent
SUPPORT = TESTS / "support"
# Files that pytest or Python read by their name.
FIXED_NAMES = {"__init__.py", "conftest.py"}
CASES_SUFFIX = "_cases.py"


def _python_files(folder: Path) -> list[Path]:
    return sorted(path for path in folder.glob("*.py") if path.name not in FIXED_NAMES)


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    } | {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }


def test_a_file_beside_the_tests_is_a_test_or_a_table_of_cases() -> None:
    misnamed = [
        path.name
        for path in _python_files(TESTS)
        if not path.name.startswith("test_") and not path.name.endswith(CASES_SUFFIX)
    ]

    assert misnamed == [], "name a test test_<subject>.py and its cases <subject>_cases.py"


def test_a_table_of_cases_is_read_by_a_test() -> None:
    tests = [path for path in _python_files(TESTS) if path.name.startswith("test_")]
    imported = set().union(*(_imported_modules(path) for path in tests))
    tables = [
        path
        for path in [*_python_files(TESTS), *_python_files(SUPPORT)]
        if path.name.endswith(CASES_SUFFIX)
    ]

    unread = [
        path.name
        for path in tables
        if path.stem not in imported and f"support.{path.stem}" not in imported
    ]

    assert unread == []


def test_a_helper_of_the_tests_is_never_collected_as_a_test() -> None:
    collected = [path.name for path in _python_files(SUPPORT) if path.name.startswith("test_")]

    assert collected == []
