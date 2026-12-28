"""Shared pytest fixtures."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from httpx import ASGITransport, AsyncClient

from khoailanggraph.api import errors
from khoailanggraph.api.versions import V1_PREFIX
from khoailanggraph.composition.settings import get_settings
from khoailanggraph.main import create_app
from support.app import open_app
from support.documented_errors import check_documented
from support.hermetic import install_fake_provider
from support.settings import make_settings
from support.snapshots import UPDATE_OPTION

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse

    from khoailanggraph.shared.types.errors import AppError

# Hermetic suite: no gateway reads whatever the developer's backend/.env
# contains (real env vars outrank the dotenv file), and the scripted
# provider answers every run before any test starts. DECISION_PROVIDER is
# SET (not popped): an explicit env var beats the .env file in the settings
# that a run hands its nodes, so a developer's live DECISION_PROVIDER=llm
# cannot leak real gateway calls into the suite.
os.environ.pop("OPENAI_API_KEY", None)
os.environ.pop("OPENAI_BASE_URL", None)
os.environ["DECISION_PROVIDER"] = "off"
# No test sends a trace to the viewer that a developer has configured.
os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = ""
# Runs finish inside the request and pause at no review, so a test sees the whole run at once.
os.environ["RUN_EXECUTION"] = "inline"
os.environ["DEFAULT_REVIEW_CHECKPOINTS"] = "[]"
# The models file decides the default model, whatever model the developer's .env names.
os.environ["DEFAULT_MODEL"] = ""
# Nor does a test read the Anthropic key of that file.
os.environ["ANTHROPIC_API_KEY"] = ""
get_settings.cache_clear()
install_fake_provider()
# Tests that run at the same time (`-n`) keep their files apart: a temporary folder for each worker.
if worker := os.environ.get("PYTEST_XDIST_WORKER"):
    own_folder = Path(tempfile.gettempdir()) / f"khoailang-{worker}"
    own_folder.mkdir(exist_ok=True)
    tempfile.tempdir = str(own_folder)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        UPDATE_OPTION, action="store_true", help="write the snapshots instead of comparing them"
    )


@pytest.fixture(autouse=True)
def _errors_are_documented(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every error that a test sees the API send is listed for its operation in the schema."""
    send = errors.problem_response

    def checked(error: AppError, request: Request) -> JSONResponse:
        check_documented(error, request)
        return send(error, request)

    monkeypatch.setattr(errors, "problem_response", checked)


@pytest.fixture
def app() -> FastAPI:
    """An app per test with a throwaway SQLite database and console logs."""
    return create_app(
        make_settings(
            database_url="sqlite+aiosqlite:///:memory:",
            run_execution="inline",
            default_review_checkpoints=[],
        )
    )


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """An httpx client bound to the app, running the lifespan; a path is one of the API."""
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url=f"http://test{V1_PREFIX}") as http,
    ):
        yield http


@pytest.fixture
async def site_client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """An httpx client bound to the app, running the lifespan; a path is one of the site, outside
    the API."""
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://test") as http,
    ):
        yield http


@pytest.fixture
async def file_app(tmp_path: Path) -> AsyncIterator[FastAPI]:
    """An app on a database file, so the runs of the executor (sync engine) and the requests
    (async engine) see the same rows."""
    settings = make_settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'test.db'}",
    )
    async with open_app(settings) as application:
        yield application


@pytest.fixture
async def file_client(file_app: FastAPI) -> AsyncIterator[AsyncClient]:
    """A client of `file_app` that sends the origin of the web app."""
    transport = ASGITransport(app=file_app)
    async with AsyncClient(
        transport=transport,
        base_url=f"http://testserver{V1_PREFIX}",
        headers={"Origin": "http://localhost:3000"},
    ) as http:
        yield http
