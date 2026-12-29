"""Runs the jobs of an experiment, each in a process of its own.

A run that has a record is never run again, so a stopped experiment goes on where it stopped."""

from __future__ import annotations

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from threading import Lock
from typing import TYPE_CHECKING

from khoailanggraph_evals.cases import select_cases
from khoailanggraph_evals.database import database_name, prepare_database
from khoailanggraph_evals.paths import BACKEND, EVALS, REPOSITORY, experiment_label
from khoailanggraph_evals.records import CodeVersion, Job, RunFolder, recorded_runs
from khoailanggraph_evals.trace_viewer import TraceViewer, prepare_trace_viewer, run_labels

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from khoailanggraph_evals.cases import Case
    from khoailanggraph_evals.experiment import Experiment
    from khoailanggraph_evals.records import Record

SECONDS_PER_MINUTE = 60
# A run of the scripted model reaches no service: it makes no second opinion and has no key.
WITHOUT_SERVICES = {
    "DECISION_PROVIDER": "off",
    "OPENAI_API_KEY": "",
    "TYPESAFE_API_KEY": "",
    "TAVILY_API_KEY": "",
}


def _git(*arguments: str) -> str:
    done = subprocess.run(  # noqa: S603 - a fixed command
        ["git", *arguments],  # noqa: S607 - the git of the developer
        cwd=REPOSITORY,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def code_version() -> CodeVersion:
    """The code of the backend that a run would use now."""
    return CodeVersion(
        commit=_git("rev-parse", "--short", "HEAD"),
        tree=_git("rev-parse", "--short", "HEAD:backend"),
        is_dirty=bool(_git("status", "--porcelain", "--", "backend")),
    )


def plan(
    experiment: Experiment, cases: Mapping[str, Case], code: CodeVersion, *, uses_fake_models: bool
) -> list[Job]:
    """Every run of the experiment. One repeat of everything comes before the next, so that an
    experiment that stops at its limit still has comparable results."""
    return [
        Job(
            variant_name=name,
            variant=experiment.variant(name),
            case=case,
            repeat=repeat,
            max_steps=experiment.max_steps,
            max_run_cost_usd=experiment.max_run_cost_usd,
            code=code,
            uses_fake_models=uses_fake_models,
        )
        for repeat in range(1, experiment.repeats + 1)
        for case in select_cases(dict(cases), experiment.cases)
        for name in experiment.variants
    ]


def _refuse_mixture(job: Job, record: Record) -> None:
    """One experiment compares runs of the same code, cases and configuration."""
    before = record.job
    changed = [
        what
        for what, is_same in {
            "the backend": before.code.tree == job.code.tree,
            "the case": before.case.input_digest == job.case.input_digest,
            "the variant": before.variant.digest == job.variant.digest,
        }.items()
        if not is_same
    ]
    if changed:
        msg = (
            f"{job.label} was recorded before {' and '.join(changed)} changed: start a new "
            "experiment folder, or delete the results of this one"
        )
        raise ValueError(msg)


def pending(output: Path, jobs: list[Job]) -> list[Job]:
    """The jobs without a record."""
    left = []
    for job in jobs:
        record = RunFolder.of(output, job).record()
        if record is None:
            left.append(job)
        else:
            _refuse_mixture(job, record)
    return left


@dataclass(frozen=True)
class SharedServices:
    """What the runs of an experiment share: its name outside its folder, the database they write
    to, else each writes to a SQLite file of its own, and the viewer they send their spans to, if
    any."""

    experiment: str = ""
    database_url: str | None = None
    trace_viewer: TraceViewer | None = None


# Each run keeps a SQLite file of its own and sends its spans to no viewer.
ON_THEIR_OWN = SharedServices()


def environment_of(
    job: Job, folder: RunFolder, services: SharedServices = ON_THEIR_OWN
) -> dict[str, str]:
    """The environment of the process: the settings of the variant over those of this machine, what
    keeps the run apart from the data and the trace viewer of the developer, and the services of
    the experiment."""
    viewer = services.trace_viewer
    return {
        **os.environ,  # noqa: TID251 - handed on to the process
        **{name: str(value) for name, value in job.variant.settings.items()},
        **(WITHOUT_SERVICES if job.uses_fake_models else {}),
        "PYTHONPATH": str(EVALS),
        "APP_ENV": "test",
        "DATABASE_URL": services.database_url or f"sqlite+aiosqlite:///{folder.database_file}",
        "RUN_EXECUTION": "inline",
        "OTEL_EXPORTER_OTLP_ENDPOINT": "",
        **run_labels(job, services.experiment),
        **({} if viewer is None else viewer.environment()),
    }


def run_job(
    output: Path, job: Job, timeout_minutes: int, services: SharedServices = ON_THEIR_OWN
) -> Record | None:
    """Do one job in a process with the services of its experiment; None when the process gave no
    record."""
    folder = RunFolder.of(output, job)
    folder.path.mkdir(parents=True, exist_ok=True)
    folder.database_file.unlink(missing_ok=True)  # of a process that was stopped
    folder.job_file.write_text(job.model_dump_json(indent=1), "utf-8")
    with folder.log_file.open("w", encoding="utf-8") as log:
        try:
            subprocess.run(  # noqa: S603 - the Python that runs this
                [sys.executable, "-m", "khoailanggraph_evals.process", str(folder.path)],
                cwd=BACKEND,
                env=environment_of(job, folder, services),
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=timeout_minutes * SECONDS_PER_MINUTE,
                check=False,
            )
        except subprocess.TimeoutExpired:
            log.write(f"stopped after {timeout_minutes} minutes\n")
    return folder.record()


@dataclass
class Spending:
    """What the runs cost, with the most that the open ones may still cost."""

    limit: float
    spent: float
    reserved: float = 0.0
    lock: Lock = field(default_factory=Lock)

    def reserve(self, amount: float) -> bool:
        """Keep the money for a run that starts; False when it could pass the limit."""
        with self.lock:
            if self.spent + self.reserved + amount > self.limit:
                return False
            self.reserved += amount
            return True

    def settle(self, amount: float, cost: float) -> None:
        """The run has ended: what it cost replaces what was kept for it."""
        with self.lock:
            self.reserved -= amount
            self.spent += cost


def _prepare_services(output: Path) -> SharedServices:
    services = SharedServices(
        experiment_label(output), prepare_database(output), prepare_trace_viewer(output)
    )
    if services.database_url is not None:
        print(f"the runs write to the PostgreSQL database {database_name(output)}", flush=True)
    if (viewer := services.trace_viewer) is not None:
        print(f"the runs send their spans to {viewer.endpoint}, experiment {viewer.experiment_id}")
    return services


def run_jobs(output: Path, jobs: list[Job], experiment: Experiment) -> int:
    """Do the jobs and print each outcome; returns how many gave no record."""
    spent = sum(record.cost_usd for _folder, record in recorded_runs(output))
    spending = Spending(limit=experiment.max_total_cost_usd, spent=spent)
    services = _prepare_services(output) if jobs else SharedServices()

    def one(job: Job) -> bool:
        most = job.max_run_cost_usd * (1 + len(job.case.messages))
        if not spending.reserve(most):
            print(f"{job.label}: not started, it could pass the cost limit", flush=True)
            return False
        record = run_job(output, job, experiment.run_timeout_minutes, services)
        if record is None:
            # What it spent is unknown, so the most it may have spent stays reserved.
            print(f"{job.label}: no result, see {RunFolder.of(output, job).log_file}", flush=True)
            return False
        spending.settle(most, record.cost_usd)
        outcome = record.error.code if record.error else record.status
        print(
            f"{job.label}: {outcome}, {record.cost_usd:.2f} USD, {record.duration_s:.0f} s",
            flush=True,
        )
        return True

    with ThreadPoolExecutor(experiment.concurrency) as pool:
        done = list(pool.map(one, jobs))
    print(f"{sum(done)} of {len(jobs)} runs recorded, {spending.spent:.2f} USD in total")
    return done.count(False)
