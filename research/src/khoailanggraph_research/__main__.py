"""`python -m khoailanggraph_research <scenario> --out <folder>`: one run, one results file."""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from khoailanggraph.domain.run_config import RunParameters
from khoailanggraph.llm.registry import default_registry

from .baselines import METHODS, run_baseline
from .runner import run_khoailanggraph
from .scenarios import load_scenarios


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


def main() -> None:
    parser = argparse.ArgumentParser(prog="khoailanggraph_research")
    parser.add_argument("scenario", help="scenario id of the dataset")
    parser.add_argument("--out", type=Path, required=True, help="folder of the experiment")
    methods = ["khoailanggraph", *METHODS]
    parser.add_argument("--method", choices=methods, default=methods[0])
    parser.add_argument("--repeat", type=int, default=0)
    parser.add_argument("--model", default=default_registry().default_model)
    parser.add_argument("--max-cost-usd", type=float, default=6.0)
    args = parser.parse_args()

    scenario = load_scenarios()[args.scenario]
    target = args.out / "results" / f"{args.method}-{scenario.id}-r{args.repeat}.json"
    if target.exists():
        parser.error(f"{target} is already recorded")
    started_at = datetime.now(UTC).isoformat()
    if args.method == "khoailanggraph":
        record = run_khoailanggraph(
            scenario,
            model=args.model,
            parameters=RunParameters().model_dump(),
            max_cost_usd=args.max_cost_usd,
        )
    else:
        record = run_baseline(
            args.method, scenario, model=args.model, max_cost_usd=args.max_cost_usd
        )
    record = {
        "method": args.method,
        "scenario": scenario.id,
        "repeat": args.repeat,
        "git_sha": _git("rev-parse", "--short", "HEAD"),
        "git_dirty": bool(_git("status", "--porcelain")),
        "started_at": started_at,
        **record,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record, ensure_ascii=False, indent=1, default=str), "utf-8")
    print(record["status"], record["error"] or "", record["usage"], "->", target)


if __name__ == "__main__":
    main()
