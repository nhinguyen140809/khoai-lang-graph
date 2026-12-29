"""The trace viewer that the runs of an experiment send their spans to, beside their trace file.

With EVAL_TRACE_ENDPOINT set to the base address of an MLflow server, in the environment or in
backend/.env, the runner finds or makes an MLflow experiment named after the experiment folder, and
each run sends its spans there. The spans of a run carry its experiment, variant, case and repeat,
so that the viewer tells the runs apart. Without the variable, the runs only write their trace file.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import quote

import httpx
from pydantic import field_validator

from khoailanggraph.shared.settings.env import EnvSettings
from khoailanggraph_evals.paths import experiment_label

if TYPE_CHECKING:
    from pathlib import Path

    from khoailanggraph_evals.records import Job

ENDPOINT_VARIABLE = "EVAL_TRACE_ENDPOINT"
EXPERIMENT_VARIABLE = "EVAL_TRACE_EXPERIMENT_ID"
# The header by which MLflow files a span under an experiment.
EXPERIMENT_HEADER = "x-mlflow-experiment-id"
# The variable of OpenTelemetry whose `name=value` pairs every span of the process carries.
RESOURCE_VARIABLE = "OTEL_RESOURCE_ATTRIBUTES"
EXPERIMENTS_API = "/api/2.0/mlflow/experiments"
# The status of MLflow for an experiment that has no such name yet.
NOT_FOUND = 404
REQUEST_TIMEOUT_SECONDS = 10.0


class TraceViewerSettings(EnvSettings):
    """The viewer as the environment names it; an empty variable names none, also over a value of
    backend/.env."""

    eval_trace_endpoint: str | None = None
    eval_trace_experiment_id: str | None = None

    @field_validator("eval_trace_endpoint", "eval_trace_experiment_id")
    @classmethod
    def _empty_is_unset(cls, value: str | None) -> str | None:
        return value or None


@dataclass(frozen=True)
class TraceViewer:
    """Where the runs send their spans: the base address of the server and the experiment there."""

    endpoint: str
    experiment_id: str

    def headers(self) -> dict[str, str]:
        """The headers of every request that sends spans."""
        return {EXPERIMENT_HEADER: self.experiment_id}

    def environment(self) -> dict[str, str]:
        """What the process of a run reads to send its spans here."""
        return {ENDPOINT_VARIABLE: self.endpoint, EXPERIMENT_VARIABLE: self.experiment_id}


def prepare_trace_viewer(output: Path) -> TraceViewer | None:
    """The viewer of the results in `output`, with its experiment made when it is missing; None
    when no viewer is set."""
    endpoint = TraceViewerSettings().eval_trace_endpoint
    if endpoint is None:
        return None
    name = experiment_label(output)
    api = endpoint.rstrip("/") + EXPERIMENTS_API
    with httpx.Client(timeout=REQUEST_TIMEOUT_SECONDS) as client:
        found = client.get(f"{api}/get-by-name", params={"experiment_name": name})
        if found.status_code != NOT_FOUND:
            found.raise_for_status()
            return TraceViewer(endpoint, str(found.json()["experiment"]["experiment_id"]))
        made = client.post(f"{api}/create", json={"name": name})
        made.raise_for_status()
        return TraceViewer(endpoint, str(made.json()["experiment_id"]))


def viewer_of_process() -> TraceViewer | None:
    """The viewer that the runner handed to the process of this run, if any."""
    settings = TraceViewerSettings()
    endpoint, experiment_id = settings.eval_trace_endpoint, settings.eval_trace_experiment_id
    if endpoint is None or experiment_id is None:
        return None
    return TraceViewer(endpoint, experiment_id)


def run_labels(job: Job, experiment: str) -> dict[str, str]:
    """What every span of the run carries, so that the viewer tells the runs apart."""
    labels = {
        "eval.experiment": experiment,
        "eval.variant": job.variant_name,
        "eval.case": job.case.id,
        "eval.repeat": str(job.repeat),
    }
    pairs = ",".join(f"{name}={quote(value, safe='')}" for name, value in labels.items())
    return {RESOURCE_VARIABLE: pairs}
