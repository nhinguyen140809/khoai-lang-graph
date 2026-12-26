"""Phase A gate: the app factory and the operations endpoints."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from httpx import ASGITransport, AsyncClient

from khoailanggraph import main
from khoailanggraph.api.versions import V1_PREFIX
from khoailanggraph.composition.container import container_of
from khoailanggraph.main import create_app
from khoailanggraph.shared.settings import AppEnv
from support.settings import make_settings

if TYPE_CHECKING:
    from pathlib import Path

    from fastapi import FastAPI


async def test_health_responds_without_auth(site_client: AsyncClient) -> None:
    response = await site_client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_ready_responds_when_config_is_loaded(site_client: AsyncClient) -> None:
    response = await site_client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


async def test_create_app_has_no_side_effects_between_calls(app: FastAPI) -> None:
    other = create_app(container_of(app).settings())

    assert other.title == app.title
    assert container_of(other).settings() is container_of(app).settings()


async def test_docs_served_outside_production(app: FastAPI, site_client: AsyncClient) -> None:
    assert container_of(app).settings().app.app_env != AppEnv.PRODUCTION

    docs = await site_client.get("/docs")
    schema = await site_client.get("/openapi.json")

    assert docs.status_code == 200
    assert schema.status_code == 200
    assert schema.json()["info"]["title"] == "Khoailanggraph API"


async def test_docs_hidden_in_production() -> None:
    """The interactive API surface stays private in production (§security)."""
    production = create_app(
        make_settings(
            app_env="production",
            database_url="sqlite+aiosqlite:///:memory:",
        )
    )
    transport = ASGITransport(app=production)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"Origin": "http://localhost:3000"},
    ) as http:
        assert (await http.get("/docs")).status_code == 404
        assert (await http.get("/redoc")).status_code == 404
        assert (await http.get("/openapi.json")).status_code == 404


async def test_docs_served_in_production_when_enabled() -> None:
    production = create_app(
        make_settings(
            app_env="production",
            database_url="sqlite+aiosqlite:///:memory:",
            api_docs_enabled=True,
        )
    )
    transport = ASGITransport(app=production)
    async with AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"Origin": "http://localhost:3000"},
    ) as http:
        assert (await http.get("/docs")).status_code == 200


async def test_the_origin_check_reads_the_origins_of_the_app() -> None:
    app = create_app(
        make_settings(
            database_url="sqlite+aiosqlite:///:memory:",
            csrf_allowed_origins=("https://web.example",),
        )
    )
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://test") as http,
    ):
        allowed = await http.post(
            f"{V1_PREFIX}/auth/login", json={}, headers={"Origin": "https://web.example"}
        )
        refused = await http.post(
            f"{V1_PREFIX}/auth/login", json={}, headers={"Origin": "http://localhost:3000"}
        )

    assert allowed.status_code == 422
    assert refused.status_code == 403


async def test_a_failed_recovery_of_the_runs_is_logged_and_the_app_still_starts(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(_engine: object) -> None:
        msg = "the store is broken"
        raise RuntimeError(msg)

    monkeypatch.setattr(main, "recover_runs", fail)
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://test") as http,
    ):
        response = await http.get("/health")

    assert response.status_code == 200
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    errors = [line for line in lines if line["level"] == "error"]
    assert [line["event"] for line in errors] == [
        "the runs left by the last stop were not recovered"
    ]
    assert "the store is broken" in errors[0]["exception"]


async def test_the_app_does_not_start_on_a_models_config_without_a_default_model(
    tmp_path: Path,
) -> None:
    config = tmp_path / "models.yaml"
    config.write_text("defaults:\n  temperature: 0.2\n", encoding="utf-8")
    app = create_app(make_settings(models_config_file=config))

    with pytest.raises(ValueError, match=r"models\.yaml names no default model"):
        async with app.router.lifespan_context(app):
            pass


async def test_the_app_does_not_start_without_its_models_config(tmp_path: Path) -> None:
    app = create_app(make_settings(models_config_file=tmp_path / "missing.yaml"))

    with pytest.raises(FileNotFoundError, match=r"missing\.yaml"):
        async with app.router.lifespan_context(app):
            pass
