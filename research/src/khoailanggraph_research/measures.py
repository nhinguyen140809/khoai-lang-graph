"""The tables of an experiment: the measures of every run, their means, and the tests.

`uv run --with numpy --with scipy --with fastembed python -m khoailanggraph_research.measures
<experiment>`. Writes `measures/runs.csv`, `scenarios.csv`, `comparisons.csv` and, when the
raters have answered, `agreement.csv`.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from . import statistics
from .export import LEVELS, run_name
from .package import package_of_workflow

# A multilingual model is not needed: every run writes English.
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
REFERENCE = "khoailanggraph"
Embed = Callable[[list[str]], Any]


def _mean(values: list[Any]) -> float | None:
    found = [value for value in values if value is not None]
    return float(np.mean(found)) if found else None


def run_row(record: dict[str, Any], rating: dict[str, Any] | None, embed: Embed) -> tuple:
    """The measures of one run, and the vectors of its distinct requirements."""
    usage = record["usage"]
    row: dict[str, Any] = {
        "method": record["method"],
        "scenario": record["scenario"],
        "repeat": record["repeat"],
        "status": record["status"],
        "cost_usd": usage["cost_usd"],
        "input_tokens": usage["input_tokens"],
        "output_tokens": usage["output_tokens"],
        "cache_read_tokens": usage.get("cache_read_tokens"),
        "seconds": record["duration_ms"] / 1000,
    }
    if record["status"] != "succeeded":
        return row, None
    package = record.get("package") or package_of_workflow(record)
    vectors = np.asarray(embed([item["statement"] or "" for item in package["requirements"]]))
    vectors = vectors[statistics.distinct(vectors)]
    row |= {
        "requirements": len(package["requirements"]),
        "distinct_requirements": len(vectors),
        "stories": len(package["stories"]),
        "mdc": statistics.mdc(vectors),
        "chv": statistics.chv(vectors),
        "vendi": statistics.vendi(vectors),
        "traceable_share": statistics.traceable_share(record),
    }
    personas = [json.dumps(persona, ensure_ascii=False) for persona in package["personas"]]
    row["persona_vendi"] = statistics.vendi(embed(personas)) if len(personas) > 1 else None
    if "items" in record:
        conflicts = [item for item in record["items"] if item["kind"] == "conflict"]
        settled = [item for item in conflicts if item["content"].get("resolution")]
        row["conflicts"] = len(conflicts)
        row["settled_share"] = len(settled) / len(conflicts) if conflicts else None
    if rating:
        row["stakeholder_coverage"] = rating["stakeholder_coverage"]
        row["latent_needs"] = rating["latent_needs"]
        for level in ("package", "personas"):
            for name, score in rating.get(level, {}).items():
                row[f"judge_{level}_{name}"] = score
        for level in ("requirement", "user_story"):
            items = list(rating[level].values())
            for name in items[0] if items else []:
                row[f"judge_{level}_{name}"] = _mean([item[name] for item in items])
    return row, vectors


NOT_MEASURES = {"method", "scenario", "repeat", "status"}


def by_scenario(rows: list[dict[str, Any]], vectors: dict[tuple, Any]) -> list[dict[str, Any]]:
    """The runs of a method on a scenario as one line: means, variation, overlap, failures."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault((row["method"], row["scenario"]), []).append(row)
    table = []
    for (method, scenario), runs in sorted(groups.items()):
        line: dict[str, Any] = {
            "method": method,
            "scenario": scenario,
            "runs": len(runs),
            "failed": sum(run["status"] != "succeeded" for run in runs),
        }
        names = dict.fromkeys(name for run in runs for name in run if name not in NOT_MEASURES)
        for name in names:
            values = [run[name] for run in runs if run.get(name) is not None]
            line[name] = _mean(values)
            line[f"cv_{name}"] = statistics.variation(values)
        found = [vectors[key] for key in sorted(vectors) if key[:2] == (method, scenario)]
        line["overlap"] = statistics.overlap(found)
        table.append(line)
    return table


def comparisons(table: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """KhoaiLangGraph against every other method on each measure, Holm over the methods."""
    lines = {(row["method"], row["scenario"]): row for row in table}
    methods = sorted({row["method"] for row in table} - {REFERENCE})
    names = dict.fromkeys(
        name
        for row in table
        for name in row
        if name not in NOT_MEASURES | {"runs", "failed"} and not name.startswith("cv_")
    )
    found = []
    for name in names:
        family = []
        for method in methods:
            pairs = [
                (lines[REFERENCE, scenario][name], row[name])
                for (other, scenario), row in lines.items()
                if other == method
                and row.get(name) is not None
                and lines.get((REFERENCE, scenario), {}).get(name) is not None
            ]
            if pairs:
                ours, theirs = map(list, zip(*pairs, strict=True))
                family.append(
                    {
                        "measure": name,
                        "method": method,
                        "ours": _mean(ours),
                        "theirs": _mean(theirs),
                        **statistics.paired_test(ours, theirs),
                    }
                )
        tested = [line for line in family if line["p"] is not None]
        for line, adjusted in zip(tested, statistics.holm([t["p"] for t in tested]), strict=True):
            line["p_holm"] = adjusted
        found += family
    return found


def agreement(folder: Path) -> list[dict[str, Any]]:
    """Per criterion: the agreement of the raters, and of the judge with their mean."""
    sheets = sorted((folder / "human-evaluation/raters").glob("rater-*-scores.csv"))
    key = folder / "human-evaluation/private/key.csv"
    if not sheets or not key.exists():
        return []
    with key.open(encoding="utf-8-sig") as handle:
        runs = {row["code"]: run_name(row) for row in csv.DictReader(handle)}
    human: dict[tuple[str, str], dict[tuple[str, str], list[int]]] = {}
    for sheet in sheets:
        with sheet.open(encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                score = row["score (1-5) or answer"].strip()
                if row["level"] != "written answer" and score:
                    if score not in {"1", "2", "3", "4", "5"}:
                        msg = f"{sheet.name}: '{score}' is not a score from 1 to 5"
                        raise ValueError(msg)
                    units = human.setdefault((row["level"], row["criterion"]), {})
                    units.setdefault((row["package"], row["item"]), []).append(int(score))
    levels = {label: level for level, label in LEVELS.items()}
    table = []
    for (label, criterion), units in human.items():
        level = levels[label]
        judged: dict[str, list[float]] = {}
        rated: dict[str, list[float]] = {}
        for (code, item), scores in units.items():
            path = folder / "judge" / f"{runs[code]}.json"
            if not path.exists():
                continue
            rating = json.loads(path.read_text("utf-8")).get(level, {})
            rating = rating.get(item, {}) if item else rating
            if criterion in rating:
                judged.setdefault(code, []).append(rating[criterion])
                rated.setdefault(code, []).append(float(np.mean(scores)))
        # The scores of the items of a package are averaged per package.
        rho = statistics.spearman(
            [float(np.mean(judged[code])) for code in judged],
            [float(np.mean(rated[code])) for code in judged],
        )
        table.append(
            {
                "level": level,
                "criterion": criterion,
                "alpha": statistics.krippendorff_ordinal(list(units.values())),
                "packages_compared": len(judged),
                "spearman_judge": rho,
                "judge_agrees": None if rho is None else rho >= 0.6,  # noqa: PLR2004 - the plan
            }
        )
    return table


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    names = list(dict.fromkeys(name for row in rows for name in row))
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, names)
        writer.writeheader()
        writer.writerows(rows)


def measure(folders: list[Path], out: Path, embed: Embed) -> None:
    rows, vectors = [], {}
    for folder in folders:
        for path in sorted((folder / "results").glob("*.json")):
            record = json.loads(path.read_text("utf-8"))
            rating_path = folder / "judge" / f"{run_name(record)}.json"
            rating = json.loads(rating_path.read_text("utf-8")) if rating_path.exists() else None
            row, found = run_row(record, rating, embed)
            rows.append(row)
            if found is not None:
                vectors[record["method"], record["scenario"], record["repeat"]] = found
    out.mkdir(parents=True, exist_ok=True)
    table = by_scenario(rows, vectors)
    _write(out / "runs.csv", rows)
    _write(out / "scenarios.csv", table)
    _write(out / "comparisons.csv", comparisons(table))
    if found_agreement := [line for folder in folders for line in agreement(folder)]:
        _write(out / "agreement.csv", found_agreement)


def main() -> None:
    parser = argparse.ArgumentParser(prog="khoailanggraph_research.measures")
    parser.add_argument("experiments", type=Path, nargs="+", help="folders with results/")
    parser.add_argument("--embedding-model", default=EMBEDDING_MODEL)
    args = parser.parse_args()

    from fastembed import TextEmbedding  # noqa: PLC0415 - installed only for this command

    model = TextEmbedding(args.embedding_model)
    out = args.experiments[0] / "measures"
    measure(args.experiments, out, lambda texts: np.stack(list(model.embed(texts))))
    print(out)


if __name__ == "__main__":
    main()
