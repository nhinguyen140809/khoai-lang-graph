"""The process that does one job: the app of the product on a database of its own.

    python -m khoailanggraph_evals.process <folder of the run>

A process for each run keeps the runs apart: the settings of the variant are the environment of the
process, and the tracing of the product, which is one for a process, holds the spans of one run.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from httpx import ASGITransport, AsyncClient
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor

from khoailanggraph.main import create_app
from khoailanggraph.modules.workflow import MAIN_WORKFLOW, latest_definition
from khoailanggraph.shared.observability.tracing import (
    PayloadMode,
    otlp_processor,
    start_tracing,
)
from khoailanggraph.shared.time.system_clock import utcnow
from khoailanggraph_evals.client import SUCCEEDED, AppClient, CaseWalk
from khoailanggraph_evals.paths import BACKEND
from khoailanggraph_evals.records import Job, Record, RunError, RunFolder
from khoailanggraph_evals.spans import cost_of
from khoailanggraph_evals.trace_viewer import viewer_of_process

if TYPE_CHECKING:
    from opentelemetry.sdk.trace import SpanProcessor

    from khoailanggraph.shared.kernel.agent_role import AgentRole

SERVICE_NAME = "khoailanggraph-evals"
BASE_URL = "http://evals"
# The assistant answered a message that should have started a run of the workflow.
NO_RUN = RunError(
    code="no_workflow_run", message="The assistant answered; no run started.", stage=""
)


def install_fake_models() -> None:
    """Answer with the scripted model of the backend tests, which costs nothing."""
    sys.path.insert(0, str(BACKEND / "tests"))
    importlib.import_module("support.hermetic").install_fake_provider()


def _with_models(job: Job) -> Job:
    """The job with the model of each agent role. The scripted model serves every role itself."""
    models: dict[AgentRole, str] = {}
    if not job.uses_fake_models:
        agent_roles = latest_definition().roles.agent_roles()
        every = dict.fromkeys(agent_roles, job.variant.model) if job.variant.model else {}
        models = {**every, **job.variant.models}
    return job.model_copy(update={"variant": job.variant.model_copy(update={"models": models})})


def _error_of(runs: list[dict[str, Any]]) -> RunError | None:
    """Why the case did not reach its end, from its last run."""
    last = runs[-1]
    if last["workflow_name"] != MAIN_WORKFLOW.name:
        return NO_RUN
    if last["status"] == SUCCEEDED:
        return None
    return RunError.model_validate(last["error"])


async def walk_case(job: Job, folder: RunFolder) -> tuple[CaseWalk, RunError | None]:
    """Walk the case through an app of its own and write the project it ends with."""
    app = create_app()
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url=BASE_URL, headers={"Origin": BASE_URL}) as http,
    ):
        walk = CaseWalk(AppClient(http), _with_models(job))
        await walk.walk()
        outcome = await walk.outcome()
    folder.project_file.write_text(json.dumps(outcome, ensure_ascii=False, indent=1), "utf-8")
    return walk, _error_of(walk.runs)


def do_job(folder: RunFolder) -> None:
    """Do the job of the folder and write its record."""
    job = Job.model_validate_json(folder.job_file.read_text("utf-8"))
    if job.uses_fake_models:
        install_fake_models()
    started_at, started = utcnow(), time.monotonic()
    with folder.trace_file.open("w", encoding="utf-8") as lines:
        exporter = ConsoleSpanExporter(
            out=lines, formatter=lambda span: span.to_json(indent=None) + "\n"
        )
        processors: list[SpanProcessor] = [SimpleSpanProcessor(exporter)]
        if (viewer := viewer_of_process()) is not None:
            processors.append(otlp_processor(viewer.endpoint, viewer.headers()))
        stop = start_tracing(SERVICE_NAME, processors, PayloadMode.FULL)
        try:
            walk, error = asyncio.run(walk_case(job, folder))
        finally:
            stop()
    record = Record(
        job=job,
        status="succeeded" if error is None else "failed",
        error=error,
        cost_usd=cost_of(folder.spans()),
        duration_s=round(time.monotonic() - started, 1),
        started_at=started_at.isoformat(timespec="seconds"),
        reviews=walk.reviews,
    )
    folder.record_file.write_text(record.model_dump_json(indent=1), "utf-8")


if __name__ == "__main__":
    do_job(RunFolder(Path(sys.argv[1])))
