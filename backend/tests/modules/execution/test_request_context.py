"""Every request and every run has an id that the lines logged while serving it carry."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast
from uuid import UUID, uuid4

import pytest
import structlog
from httpx import ASGITransport, AsyncClient
from structlog.contextvars import merge_contextvars

from khoailanggraph.api.request_context import REQUEST_ID_HEADER
from khoailanggraph.main import create_app
from khoailanggraph.modules.execution.infrastructure.job_kinds import RUN_JOB
from khoailanggraph.modules.execution.infrastructure.walk import run_jobs
from khoailanggraph.shared.jobs import Claim
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from support.params import as_params
from support.settings import make_settings

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy import Engine

    from khoailanggraph.modules.execution.adapters import RunJobDependencies


@dataclass(frozen=True)
class IdCase:
    name: str
    sent: str | None
    kept: bool
    pending: str | None = None


CASES = [
    IdCase("an id set by a proxy is kept", "proxy-42.a_b", kept=True),
    IdCase("no id gets a new one", None, kept=False),
    IdCase("an id that could split a log line is replaced", "x\ninjected=1", kept=False),
    IdCase("an id longer than 128 characters is replaced", "a" * 129, kept=False),
]


@pytest.mark.parametrize("case", as_params(CASES))
async def test_the_response_carries_the_id_of_the_request(
    site_client: AsyncClient, case: IdCase
) -> None:
    headers = {REQUEST_ID_HEADER: case.sent} if case.sent is not None else {}

    response = await site_client.get("/health", headers=headers)

    answered = response.headers[REQUEST_ID_HEADER]
    assert (answered == case.sent) is case.kept
    assert answered.isprintable()


async def test_a_line_logged_while_serving_carries_the_id(
    app: FastAPI, site_client: AsyncClient
) -> None:
    @app.get("/logs-a-line")
    async def logs_a_line() -> dict[str, str]:
        structlog.get_logger("test").info("served")
        return {}

    with structlog.testing.capture_logs(processors=[merge_contextvars]) as lines:
        response = await site_client.get("/logs-a-line", headers={REQUEST_ID_HEADER: "req-1"})

    assert response.status_code == 200
    assert [line.get("request_id") for line in lines if line["event"] == "served"] == ["req-1"]


async def test_a_response_to_an_error_nobody_caught_carries_the_id_too() -> None:
    app = create_app(make_settings(database_url="sqlite+aiosqlite:///:memory:"))

    @app.get("/boom")
    async def boom() -> None:
        msg = "a bug"
        raise RuntimeError(msg)

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        response = await http.get("/boom", headers={REQUEST_ID_HEADER: "req-500"})

    assert response.status_code == 500
    assert response.headers[REQUEST_ID_HEADER] == "req-500"


def test_a_line_logged_while_a_run_walks_carries_the_id_of_the_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first, second = RunId(uuid4()), RunId(uuid4())

    class LoggingWalker:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def execute(self, _resume: UUID | None = None) -> None:
            structlog.get_logger("test").info("walked")

    monkeypatch.setattr(run_jobs, "RunExecution", LoggingWalker)
    monkeypatch.setattr(run_jobs.RunJobHandler, "_has_work", lambda _self, _claim: True)
    handler = run_jobs.RunJobHandler(cast("Engine", None), cast("RunJobDependencies", None))

    with structlog.testing.capture_logs(processors=[merge_contextvars]) as lines:
        for run_id in (first, second):
            handler.run(Claim(uuid4(), RUN_JOB, run_jobs.run_payload(run_id), 1, 0))

    assert [line.get("run_id") for line in lines] == [str(first), str(second)]
