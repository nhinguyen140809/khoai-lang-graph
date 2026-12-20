"""`python -m khoailanggraph_research <scenario> --out <folder>`: one run, one results file."""

from __future__ import annotations

import argparse
from pathlib import Path

from khoailanggraph.llm.registry import default_registry

from .methods import METHODS
from .run import record_run, result_path
from .scenarios import load_scenarios


def main() -> None:
    parser = argparse.ArgumentParser(prog="khoailanggraph_research")
    parser.add_argument("scenario", help="scenario id of the dataset")
    parser.add_argument("--out", type=Path, required=True, help="folder of the experiment")
    parser.add_argument("--method", choices=list(METHODS), default="khoailanggraph")
    parser.add_argument("--repeat", type=int, default=0)
    parser.add_argument("--model", default=default_registry().default_model)
    parser.add_argument("--max-cost-usd", type=float, default=6.0)
    args = parser.parse_args()

    scenario = load_scenarios()[args.scenario]
    try:
        record = record_run(
            args.out,
            scenario,
            method=args.method,
            name=args.method,
            repeat=args.repeat,
            model=args.model,
            max_cost_usd=args.max_cost_usd,
        )
    except FileExistsError as exc:
        parser.error(str(exc))
    target = result_path(args.out, args.method, scenario.id, args.repeat)
    print(record["status"], record["error"] or "", record["usage"], "->", target)


if __name__ == "__main__":
    main()
