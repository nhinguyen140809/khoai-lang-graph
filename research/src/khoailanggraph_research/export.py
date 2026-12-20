"""The files that go to the human raters, without any trace of the method.

`raters/` is sent out: one file per package under a random code, and one sheet per rater.
`private/key.csv` links each code to its method and run and stays with the team.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path
from typing import Any

from .package import package_of, render, run_name
from .rubric import LEVELS, SEED, load_rubric, sample_numbers
from .scenarios import load_scenarios

WRITTEN_ANSWERS = ("missing needs", "strongest point", "weakest point")
BACKGROUND = (
    "role",
    "experience",
    "knowledge of ISO/IEC/IEEE 29148",
    "knowledge of the INVEST criteria",
    "knowledge of each domain",
    "consent (yes or no)",
    "time spent",
    "comments on the rubric",
)


def _criteria(group: str) -> list[str]:
    return [criterion["key"] for criterion in load_rubric()[group]]


def rubric_text() -> str:
    """The rubric as the raters read it."""
    out = [
        "# Rating rubric",
        "",
        "Score each criterion from 1 (very poor) to 5 (excellent). "
        "Scores 2 and 4 lie between the described ones.",
    ]
    for group, criteria in load_rubric().items():
        out += ["", f"## {LEVELS[group].capitalize()}"]
        for criterion in criteria:
            out += ["", f"### {criterion['key']}: {criterion['question']}", ""]
            out += [f"- {score}: {text}" for score, text in criterion["scores"].items()]
    return "\n".join(out) + "\n"


def _sheet_rows(code: str, package: dict[str, Any], run: str) -> list[list[str]]:
    rows = [[code, LEVELS["package"], "", name] for name in _criteria("package")]
    for prefix, items, group in (
        ("R", package["requirements"], "requirement"),
        ("U", package["stories"], "user_story"),
    ):
        for number in sample_numbers(run, prefix, len(items)):
            rows += [[code, LEVELS[group], f"{prefix}{number}", name] for name in _criteria(group)]
    if package["personas"]:
        rows += [[code, LEVELS["personas"], "", name] for name in _criteria("personas")]
    rows += [[code, "written answer", "", name] for name in WRITTEN_ANSWERS]
    return rows


def _write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def export(records: list[dict[str, Any]], briefs: dict[str, str], out: Path, raters: int) -> None:
    rng = random.Random(SEED)  # noqa: S311 - a repeatable choice, not a secret
    runs: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for record in records:
        if record["status"] == "succeeded":
            runs.setdefault((record["scenario"], record["method"]), []).append(record)
    chosen = {
        pair: rng.choice(sorted(found, key=lambda record: record["repeat"]))
        for pair, found in sorted(runs.items())
    }
    codes = rng.sample(range(1000, 10000), len(chosen))
    (out / "raters/packages").mkdir(parents=True, exist_ok=True)
    (out / "private").mkdir(parents=True, exist_ok=True)

    key_rows: list[list[str]] = []
    sheets: dict[str, list[tuple[str, list[list[str]]]]] = {}
    for ((scenario, method), record), number in zip(chosen.items(), codes, strict=True):
        code = f"PKG-{number}"
        package = package_of(record)
        (out / f"raters/packages/{code}.md").write_text(
            render(code, briefs[scenario], package), "utf-8"
        )
        key_rows.append([code, method, scenario, str(record["repeat"]), record.get("git_sha", "")])
        sheets.setdefault(scenario, []).append((code, _sheet_rows(code, package, run_name(record))))
    _write_csv(
        out / "private/key.csv", ["code", "method", "scenario", "repeat", "git_sha"], key_rows
    )

    # Every scenario goes to two raters, its packages together and in a shuffled order.
    assigned: list[list[list[str]]] = [[] for _ in range(raters)]
    rankings: list[list[list[str]]] = [[] for _ in range(raters)]
    turn = 0
    for scenario, packages in sorted(sheets.items()):
        for _ in range(2):
            rater = turn % raters
            turn += 1
            order = rng.sample(packages, len(packages))
            assigned[rater] += [row for _, rows in order for row in rows]
            rankings[rater] += [[scenario, code, ""] for code, _ in order]
    for index, (rows, ranking) in enumerate(zip(assigned, rankings, strict=True), 1):
        _write_csv(
            out / f"raters/rater-{index}-scores.csv",
            ["package", "level", "item", "criterion", "score (1-5) or answer"],
            [[*row, ""] for row in rows],
        )
        _write_csv(
            out / f"raters/rater-{index}-ranking.csv",
            ["scenario", "package", "rank (1 = best)", "would give to a team (yes or no)"],
            [[*row, ""] for row in ranking],
        )
        _write_csv(
            out / f"raters/rater-{index}-background.csv",
            ["question", "answer"],
            [[question, ""] for question in BACKGROUND],
        )
    (out / "raters/rubric.md").write_text(rubric_text(), "utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(prog="khoailanggraph_research.export")
    parser.add_argument("experiment", type=Path, help="folder with results/")
    parser.add_argument("--raters", type=int, default=4)
    parser.add_argument("--methods", nargs="+", help="the methods that people rate")
    args = parser.parse_args()
    records = [
        json.loads(path.read_text("utf-8")) for path in (args.experiment / "results").glob("*.json")
    ]
    if args.methods:
        records = [record for record in records if record["method"] in args.methods]
    briefs = {key: scenario.brief for key, scenario in load_scenarios().items()}
    out = args.experiment / "human-evaluation"
    if out.exists():
        # The sheets in it may hold ratings, and an old package must not go out with new ones.
        parser.error(f"{out} exists; move it away before exporting again")
    export(records, briefs, out, args.raters)


if __name__ == "__main__":
    main()
