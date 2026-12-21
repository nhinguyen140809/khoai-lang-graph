"""The commands of the evaluation; `python -m khoailanggraph_evals --help` lists them."""

from __future__ import annotations

import argparse
import shutil
import sys
from typing import TYPE_CHECKING

from khoailanggraph_evals.cases import load_cases
from khoailanggraph_evals.checks import all_problems, local_overrides
from khoailanggraph_evals.compare import Thresholds, compare, reasons_against
from khoailanggraph_evals.experiment import load_experiment
from khoailanggraph_evals.model import load_yaml
from khoailanggraph_evals.paths import CASES, EXPERIMENTS, THRESHOLDS
from khoailanggraph_evals.publish import publish
from khoailanggraph_evals.report import SUMMARY_FILE, comparison_text, summary_of
from khoailanggraph_evals.runner import code_version, pending, plan, run_jobs
from khoailanggraph_evals.scores import SCORES_FILE, load_scores, score_experiment

if TYPE_CHECKING:
    from pathlib import Path

# The results of the scripted model, inside the folder of the experiment.
FAKE = "fake"
VARIANT_SEPARATOR = ":"
DEFAULT_VARIANT = "baseline"


def _folder(name: str) -> Path:
    folder = EXPERIMENTS / name
    if not folder.is_dir():
        known = ", ".join(sorted(path.name for path in EXPERIMENTS.iterdir() if path.is_dir()))
        msg = f"no experiment is named {name!r}; there are: {known}"
        raise ValueError(msg)
    return folder


def check(_args: argparse.Namespace) -> int:
    """Check every data file."""
    cases = load_cases(CASES)
    problems = all_problems(cases, EXPERIMENTS, THRESHOLDS)
    print("\n".join(problems) or f"{len(cases)} cases, no problem")
    return int(bool(problems))


def _write_scores(folder: Path, title: str) -> None:
    scores = score_experiment(folder, load_cases(CASES))
    (folder / SCORES_FILE).write_text(scores.model_dump_json(indent=1) + "\n", "utf-8")
    summary = folder / SUMMARY_FILE
    summary.write_text(summary_of(title, scores), "utf-8")
    print(f"written: {summary}")


def run(args: argparse.Namespace) -> int:
    """Run what an experiment still lacks, then score it."""
    folder = _folder(args.experiment)
    if check(args):
        return 1
    experiment = load_experiment(folder)
    output = folder / FAKE if args.fake_models else folder
    if args.fake_models:
        shutil.rmtree(output, ignore_errors=True)  # only results of the scripted model
    elif overrides := local_overrides(experiment):
        names = ", ".join(overrides)
        print(f"this machine overrides config/app.yaml: {names}")
        print("write them in the `settings` of the experiment, or unset them")
        return 1
    code = code_version()
    jobs = plan(experiment, load_cases(CASES), code, uses_fake_models=args.fake_models)
    left = pending(output, jobs)[: args.limit]
    most = sum(job.max_run_cost_usd * (1 + len(job.case.messages)) for job in left)
    limit = min(most, experiment.max_total_cost_usd)
    print(f"{len(left)} runs to do, {len(jobs)} in all; at most {limit:.2f} USD")
    if code.is_dirty:
        print("the backend has uncommitted changes: the results cannot be repeated from a commit")
    if args.dry_run:
        print("\n".join(job.label for job in left))
        return 0
    without_record = run_jobs(output, left, experiment)
    _write_scores(output, args.experiment)
    return int(without_record > 0)


def score(args: argparse.Namespace) -> int:
    """Score the recorded runs again, after a metric or an expectation changed."""
    _write_scores(_folder(args.experiment), args.experiment)
    return 0


def publish_documents(args: argparse.Namespace) -> int:
    """Write the documents and the trace of each run, to share them."""
    written = publish(_folder(args.experiment))
    print(f"{len(written)} pages written")
    return 0


def compare_experiments(args: argparse.Namespace) -> int:
    """Compare two variants, of one experiment or of two."""
    sides = []
    for side in (args.baseline, args.candidate):
        name, _, variant = side.partition(VARIANT_SEPARATOR)
        runs = load_scores(_folder(name)).of_variant(variant or DEFAULT_VARIANT)
        if not runs:
            msg = f"{name} has no run of the variant {variant or DEFAULT_VARIANT!r}"
            raise ValueError(msg)
        sides.append(runs)
    comparison = compare(sides[0], sides[1], load_yaml(Thresholds, THRESHOLDS), args.target)
    reasons = reasons_against(comparison, args.target)
    print(comparison_text(comparison, args.target, reasons))
    return int(bool(reasons))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="khoailanggraph_evals", description=__doc__)
    commands = parser.add_subparsers(required=True)

    command = commands.add_parser("check", help="check the cases, experiments and thresholds")
    command.set_defaults(do=check)

    command = commands.add_parser("run", help="run what an experiment still lacks, and score it")
    command.add_argument("experiment", help="a folder of experiments/")
    command.add_argument("--fake-models", action="store_true", help="the scripted model, no cost")
    command.add_argument("--limit", type=int, help="do at most this many runs")
    command.add_argument("--dry-run", action="store_true", help="list the runs, do none")
    command.set_defaults(do=run)

    command = commands.add_parser("score", help="score the recorded runs again")
    command.add_argument("experiment", help="a folder of experiments/")
    command.set_defaults(do=score)

    command = commands.add_parser(
        "publish", help="write the documents and the trace of each run to share them"
    )
    command.add_argument("experiment", help="a folder of experiments/")
    command.set_defaults(do=publish_documents)

    command = commands.add_parser("compare", help="say whether a change is worth keeping")
    command.add_argument("baseline", help="experiment, or experiment:variant")
    command.add_argument("candidate", help="experiment, or experiment:variant")
    command.add_argument("--target", required=True, help="the metric that the change is to improve")
    command.set_defaults(do=compare_experiments)
    return parser


def main() -> int:
    """Run the command of the command line."""
    args = _parser().parse_args()
    try:
        result: int = args.do(args)
    except (ValueError, FileNotFoundError) as error:
        print(f"error: {error}")
        return 1
    return result


if __name__ == "__main__":
    sys.exit(main())
