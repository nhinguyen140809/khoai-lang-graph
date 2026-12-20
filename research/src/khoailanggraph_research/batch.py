"""Every run of an experiment, from its `config.yaml`.

A recorded run is skipped, so a stopped batch is resumed by starting it again. A batch stops
before a run that could pass the cost limit of the experiment.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

from khoailanggraph.llm.registry import default_registry

from .methods import METHODS
from .run import record_run, result_path
from .scenarios import load_scenarios


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: str
    parameters: dict[str, int] = Field(default_factory=dict)
    # The scenarios of this entry, when they are not all of the experiment.
    cases: list[str] | None = None


class Experiment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cases: list[str]
    repeats: int = Field(ge=1)
    max_total_cost_usd: float = Field(gt=0)
    max_run_cost_usd: float = Field(gt=0)
    model: str | None = None
    methods: dict[str, Entry]


def load_experiment(folder: Path) -> Experiment:
    config = yaml.safe_load((folder / "config.yaml").read_text("utf-8"))
    experiment = Experiment.model_validate(config)
    unknown = {entry.method for entry in experiment.methods.values()} - set(METHODS)
    cases = set(experiment.cases)
    for entry in experiment.methods.values():
        cases |= set(entry.cases or [])
    unknown |= cases - set(load_scenarios())
    if unknown:
        msg = f"unknown methods or scenarios: {sorted(unknown)}"
        raise ValueError(msg)
    return experiment


def planned(experiment: Experiment) -> list[tuple[str, str, int]]:
    """(name, scenario, repeat) of every run, one repeat of everything before the next, so that
    a batch that stops at its limit holds comparable results."""
    return [
        (name, case, repeat)
        for repeat in range(experiment.repeats)
        for case in load_scenarios()
        for name, entry in experiment.methods.items()
        if case in (entry.cases or experiment.cases)
    ]


def spent(folder: Path) -> float:
    return sum(
        json.loads(path.read_text("utf-8"))["usage"]["cost_usd"]
        for path in (folder / "results").glob("*.json")
    )


def run_batch(folder: Path, *, limit: int | None = None, record: Any = record_run) -> str:
    experiment = load_experiment(folder)
    scenarios = load_scenarios()
    model = experiment.model or default_registry().default_model
    pending = [run for run in planned(experiment) if not result_path(folder, *run).exists()]
    for done, (name, case, repeat) in enumerate(pending):
        if limit is not None and done >= limit:
            return f"stopped at --limit, {len(pending) - done} runs left"
        cost = spent(folder)
        if cost + experiment.max_run_cost_usd > experiment.max_total_cost_usd:
            return (
                f"stopped at the cost limit after {cost:.2f} USD, {len(pending) - done} runs left"
            )
        entry = experiment.methods[name]
        print(f"[{done + 1}/{len(pending)}] {name} {case} r{repeat} ({cost:.2f} USD)", flush=True)
        result = record(
            folder,
            scenarios[case],
            method=entry.method,
            name=name,
            repeat=repeat,
            model=model,
            max_cost_usd=experiment.max_run_cost_usd,
            parameters=entry.parameters,
        )
        print(f"  {result['status']} {result['error'] or ''}", flush=True)
    return f"all runs recorded, {spent(folder):.2f} USD"


def main() -> None:
    parser = argparse.ArgumentParser(prog="khoailanggraph_research.batch")
    parser.add_argument("experiment", type=Path, help="folder with config.yaml")
    parser.add_argument("--limit", type=int, help="run at most this many of the pending runs")
    parser.add_argument("--dry-run", action="store_true", help="list the pending runs")
    args = parser.parse_args()
    if args.dry_run:
        experiment = load_experiment(args.experiment)
        pending = [
            run for run in planned(experiment) if not result_path(args.experiment, *run).exists()
        ]
        for run in pending:
            print(*run)
        print(f"{len(pending)} runs pending, {spent(args.experiment):.2f} USD spent")
        return
    print(run_batch(args.experiment, limit=args.limit))


if __name__ == "__main__":
    main()
