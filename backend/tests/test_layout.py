"""The files of the tests follow the naming of the test layout: a test file starts with `test_`,
a table of cases ends with `_cases` and is read by a test, and a helper never looks like a test.
The tests sit in folders that follow the code: one per module under `modules/`, and one for each
other part of the application."""

from __future__ import annotations

import ast
from pathlib import Path

TESTS = Path(__file__).parent
SUPPORT = TESTS / "support"
# Files that pytest or Python read by their name.
FIXED_NAMES = {"__init__.py", "conftest.py"}
# Folders that hold the rules and the helpers of the suite, not tests of the application.
NOT_TEST_FOLDERS = {"support", "architecture", "__pycache__"}
CASES_SUFFIX = "_cases.py"


def _python_files(folder: Path) -> list[Path]:
    return sorted(path for path in folder.glob("*.py") if path.name not in FIXED_NAMES)


def _test_folder_files() -> list[Path]:
    """The Python files beside the tests, in `tests/` and in each folder below it."""
    folders = [
        folder
        for folder in [TESTS, *TESTS.rglob("*")]
        if folder.is_dir() and not NOT_TEST_FOLDERS & set(folder.relative_to(TESTS).parts)
    ]
    return [path for folder in folders for path in _python_files(folder)]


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
        for path in _test_folder_files()
        if not path.name.startswith("test_") and not path.name.endswith(CASES_SUFFIX)
    ]

    assert misnamed == [], "name a test test_<subject>.py and its cases <subject>_cases.py"


def test_a_table_of_cases_is_read_by_a_test() -> None:
    tests = [path for path in _test_folder_files() if path.name.startswith("test_")]
    imported = set().union(*(_imported_modules(path) for path in tests))
    tables = [
        path
        for path in [*_test_folder_files(), *_python_files(SUPPORT)]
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
