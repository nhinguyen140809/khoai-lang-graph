#!/usr/bin/env python
"""Turn the coverage that pytest measured into Markdown, for the job summary and the comment of a
pull request: the whole package, then each feature, each workflow and each other package.

    uv run pytest --cov --cov-report=json
    uv run python scripts/coverage_report.py coverage.json
    git diff --unified=0 --relative main -- src > changes.diff
    uv run python scripts/coverage_report.py coverage.json --diff changes.diff

With a diff it also lists the lines that the diff adds or changes and that no test runs. It needs
only the standard library. It reports and checks no minimum; a missing file is an error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

# By its first line the comment on a pull request is found again.
MARKER = "<!-- backend-coverage-report -->"
PACKAGE = PurePosixPath("src/khoailanggraph")
# The packages whose parts are listed one by one.
SPLIT_PACKAGES = ("features", "modules")
NEW_FILE = re.compile(r"^\+\+\+ b/(?P<path>.+)$")
HUNK = re.compile(r"^@@ -\S+ \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")


@dataclass
class Tally:
    """How many of the lines and of the branches the tests ran."""

    lines: int = 0
    lines_run: int = 0
    branches: int = 0
    branches_run: int = 0

    def add(self, summary: Mapping[str, int]) -> None:
        self.lines += summary["num_statements"]
        self.lines_run += summary["covered_lines"]
        self.branches += summary["num_branches"]
        self.branches_run += summary["covered_branches"]

    def row(self, label: str) -> str:
        return (
            f"| {label} | {percent(self.lines_run, self.lines)} "
            f"| {percent(self.branches_run, self.branches)} |"
        )


def percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "-"


def area_of(path: str) -> str:
    """The part of the package that a file belongs to, such as `features/runs` or `platform`."""
    parts = PurePosixPath(path).relative_to(PACKAGE).parts
    depth = 2 if parts[0] in SPLIT_PACKAGES else 1
    return "/".join(parts[:depth])


def changed_lines(diff: str) -> dict[str, set[int]]:
    """The lines that a diff without context adds or changes, by the path of the new file."""
    lines: dict[str, set[int]] = defaultdict(set)
    path = None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            path = None
        elif path is None and (file := NEW_FILE.match(line)):
            path = file["path"]
        elif path is not None and (hunk := HUNK.match(line)):
            start = int(hunk["start"])
            lines[path].update(range(start, start + int(hunk["count"] or 1)))
    return lines


def ranges(numbers: Iterable[int]) -> str:
    """The numbers in short, such as `3-5, 9`."""
    spans: list[list[int]] = []
    for number in sorted(numbers):
        if spans and number == spans[-1][1] + 1:
            spans[-1][1] = number
        else:
            spans.append([number, number])
    return ", ".join(str(first) if first == last else f"{first}-{last}" for first, last in spans)


def area_table(coverage: Mapping[str, Any]) -> list[str]:
    total = Tally()
    areas: dict[str, Tally] = defaultdict(Tally)
    for path, entry in coverage["files"].items():
        total.add(entry["summary"])
        areas[area_of(path)].add(entry["summary"])
    return [
        "| Area | lines | branches |",
        "|---|---:|---:|",
        total.row("**All of src**"),
        *(areas[name].row(f"`{name}`") for name in sorted(areas) if areas[name].lines),
    ]


def changed_table(coverage: Mapping[str, Any], diff: str) -> list[str]:
    """The files of the diff with a changed line that no test runs."""
    changed = Tally()
    rows = []
    for path, lines in sorted(changed_lines(diff).items()):
        entry = coverage["files"].get(path)
        if entry is None:
            continue
        missing = lines.intersection(entry["missing_lines"])
        run = lines.intersection(entry["executed_lines"])
        changed.lines += len(missing) + len(run)
        changed.lines_run += len(run)
        if missing:
            name = PurePosixPath(path).relative_to(PACKAGE)
            rows.append(f"| `{name}` | {ranges(missing)} |")
    if not changed.lines:
        return ["This pull request changes no line of code in `src`."]
    covered = percent(changed.lines_run, changed.lines)
    summary = f"The tests run {covered} of the lines of code that this pull request changes."
    if not rows:
        return [summary]
    return [summary, "", "| File | Changed lines that no test runs |", "|---|---|", *rows]


def report(coverage: Mapping[str, Any], diff: str | None = None) -> str:
    changes = [] if diff is None else [*changed_table(coverage, diff), ""]
    return "\n".join(
        [
            MARKER,
            "### Backend test coverage",
            "",
            *changes,
            *area_table(coverage),
            "",
            "The report only informs: no minimum is checked.",
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("coverage", type=Path, help="the JSON report of coverage.py")
    parser.add_argument(
        "--diff", type=Path, help="a diff without context, with paths from backend/"
    )
    args = parser.parse_args()
    if not args.coverage.is_file():
        sys.exit(f"There is no coverage report at {args.coverage}.")
    coverage = json.loads(args.coverage.read_text(encoding="utf-8"))
    print(report(coverage, args.diff.read_text(encoding="utf-8") if args.diff else None))


if __name__ == "__main__":
    main()
