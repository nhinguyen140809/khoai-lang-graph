"""The coverage report of a pull request: the table of the areas, and the changed lines that no
test runs."""

from __future__ import annotations

from typing import Any

import pytest

from support.scripts import load_script

coverage_report = load_script("coverage_report")

RUNS = "src/khoailanggraph/features/runs/service.py"


def _file(run: list[int], missing: list[int]) -> dict[str, Any]:
    return {
        "executed_lines": run,
        "missing_lines": missing,
        "summary": {
            "num_statements": len(run) + len(missing),
            "covered_lines": len(run),
            "num_branches": 0,
            "covered_branches": 0,
        },
    }


COVERAGE = {
    "files": {
        RUNS: _file(run=[1, 2, 3], missing=[10, 11, 12, 20]),
        "src/khoailanggraph/features/runs/router.py": _file(run=[1], missing=[]),
        "src/khoailanggraph/modules/model_access/client.py": _file(run=[1, 2], missing=[]),
        "src/khoailanggraph/features/__init__.py": _file(run=[], missing=[]),
    }
}


def _diff(path: str, *hunks: str, removed: str = "old") -> str:
    lines = [f"diff --git a/{path} b/{path}", f"--- a/{path}", f"+++ b/{path}"]
    for hunk in hunks:
        lines += [hunk, f"-{removed}", "+new"]
    return "\n".join(lines)


def test_the_files_of_a_feature_count_together_and_an_empty_file_is_left_out() -> None:
    lines = coverage_report.report(COVERAGE).splitlines()

    assert lines[0] == coverage_report.MARKER
    assert "| **All of src** | 60.0% | - |" in lines
    assert "| `features/runs` | 50.0% | - |" in lines
    assert "| `modules/model_access` | 100.0% | - |" in lines
    assert not any("__init__" in line for line in lines)


def test_only_the_changed_lines_that_no_test_runs_are_listed() -> None:
    diff = _diff(RUNS, "@@ -2 +2,2 @@ def a():", "@@ -9,0 +10,3 @@")

    text = coverage_report.report(COVERAGE, diff)

    assert "The tests run 40.0% of the lines of code" in text
    assert "| `features/runs/service.py` | 10-12 |" in text


@pytest.mark.parametrize(
    ("diff", "expected"),
    [
        pytest.param("", "changes no line of code", id="no-change"),
        pytest.param(_diff(RUNS, "@@ -5 +5 @@"), "changes no line of code", id="a-comment"),
        pytest.param(_diff(RUNS, "@@ -10,3 +9,0 @@"), "changes no line of code", id="a-deletion"),
        pytest.param(
            _diff("src/khoailanggraph/new.json", "@@ -0,0 +1,4 @@"),
            "changes no line of code",
            id="a-file-that-is-no-code",
        ),
        pytest.param(_diff(RUNS, "@@ -1 +1 @@"), "The tests run 100.0%", id="all-run"),
    ],
)
def test_a_change_without_a_missing_line_has_no_list(diff: str, expected: str) -> None:
    text = coverage_report.report(COVERAGE, diff)

    assert expected in text
    assert "Changed lines that no test runs" not in text


def test_a_changed_line_that_looks_like_a_file_name_is_not_one() -> None:
    diff = _diff(RUNS, "@@ -1 +1 @@") + "\n+++ b/other.py\n@@ -20 +20 @@"

    assert coverage_report.changed_lines(diff) == {RUNS: {1, 20}}


@pytest.mark.parametrize(
    ("numbers", "expected"),
    [([], ""), ([4], "4"), ([9, 3, 4, 5], "3-5, 9"), ([1, 3], "1, 3")],
)
def test_the_lines_are_written_as_ranges(numbers: list[int], expected: str) -> None:
    assert coverage_report.ranges(numbers) == expected
