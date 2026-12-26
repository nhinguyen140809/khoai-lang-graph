"""The Alembic revisions build the schema of the models, and carry old data over."""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from khoailanggraph.composition import table_registry  # noqa: F401 - registers the tables
from khoailanggraph.composition.settings import get_settings
from khoailanggraph.shared.database.db import Base
from support.postgres import (
    PREFIX,
    alembic_config,
    create_database,
    drop_databases,
    server_url,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from alembic.config import Config


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Config, str]]:
    server = server_url()
    url = (
        f"sqlite:///{tmp_path / 'migrations.db'}"
        if server is None
        else create_database(server, f"{PREFIX}_migrations_{os.getpid()}")
    )
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    yield alembic_config(), url
    if server is not None:
        drop_databases(server, [f"{PREFIX}_migrations_{os.getpid()}"])
    get_settings.cache_clear()


def _without_foreign_keys(connection: sa.Connection) -> None:
    """Let this transaction write a row without the rows it refers to. SQLite does not check them
    unless a connection asks for it."""
    if connection.dialect.name == "postgresql":
        connection.execute(sa.text("SET LOCAL session_replication_role = replica"))


def _ids(*names: str) -> list[sa.BindParameter[uuid.UUID]]:
    """Parameters bound as ids, in the form each database stores them."""
    return [sa.bindparam(name, type_=sa.Uuid()) for name in names]


def test_upgrade_to_head_gives_the_schema_of_the_models(database: tuple[Config, str]) -> None:
    config, url = database

    command.upgrade(config, "head")

    engine = sa.create_engine(url)
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"render_as_batch": True})
        assert compare_metadata(context, Base.metadata) == []


def test_downgrade_to_the_first_revision_and_up_again(database: tuple[Config, str]) -> None:
    config, url = database

    command.upgrade(config, "head")
    command.downgrade(config, "a3f1c2d84e01")
    command.upgrade(config, "head")

    engine = sa.create_engine(url)
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"render_as_batch": True})
        assert compare_metadata(context, Base.metadata) == []


def test_the_quote_of_a_link_becomes_the_quote_of_its_target(
    database: tuple[Config, str],
) -> None:
    config, url = database
    command.upgrade(config, "a3f1c2d84e01")
    project, source, target, link = (uuid.uuid4() for _ in range(4))
    engine = sa.create_engine(url)
    with engine.begin() as connection:
        _without_foreign_keys(connection)
        connection.execute(
            sa.text(
                "INSERT INTO trace_links (id, project_id, link_type, source_item_id,"
                " target_item_id, target_version, quote) VALUES"
                " (:id, :project, 'evidenced_by', :source, :target, 1, 'the exact words')"
            ).bindparams(*_ids("id", "project", "source", "target")),
            {"id": link, "project": project, "source": source, "target": target},
        )

    command.upgrade(config, "head")

    with engine.connect() as connection:
        row = connection.execute(
            sa.text("SELECT source_quote, target_quote FROM trace_links WHERE id = :id").bindparams(
                *_ids("id")
            ),
            {"id": link},
        ).one()
    assert row.source_quote is None
    assert row.target_quote == "the exact words"


def test_a_persona_written_with_its_current_schema_takes_that_version(
    database: tuple[Config, str],
) -> None:
    config, url = database
    command.upgrade(config, "e1f7a4c9b206")
    project, artifact, with_scores, without_scores = (uuid.uuid4() for _ in range(4))
    engine = sa.create_engine(url)
    with engine.begin() as connection:
        _without_foreign_keys(connection)
        for item, key, content in (
            (with_scores, "PER-001", b'{"scores": []}'),
            (without_scores, "PER-002", b"{}"),
        ):
            connection.execute(
                sa.text(
                    "INSERT INTO artifact_items (id, artifact_id, project_id, kind, key, position,"
                    " schema_version, content_json, version, review_status, created_at, updated_at,"
                    " created_actor, updated_actor) VALUES (:id, :artifact, :project, 'persona',"
                    " :key, 0, 1, :content, 1, 'draft', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP,"
                    " 'agent', 'agent')"
                ).bindparams(*_ids("id", "artifact", "project")),
                {
                    "id": item,
                    "artifact": artifact,
                    "project": project,
                    "key": key,
                    "content": content,
                },
            )

    command.upgrade(config, "head")

    with engine.connect() as connection:
        versions: dict[Any, Any] = dict(
            connection.execute(
                sa.text("SELECT id, schema_version FROM artifact_items").columns(
                    id=sa.Uuid(), schema_version=sa.Integer()
                )
            ).all()
        )
    assert versions == {with_scores: 2, without_scores: 1}


def test_the_usage_of_each_old_step_and_reply_becomes_one_cost(
    database: tuple[Config, str],
) -> None:
    config, url = database
    command.upgrade(config, "d6a3b8e1f420")
    run, user, project, thread, step, idle_step, turn = (uuid.uuid4() for _ in range(7))
    engine = sa.create_engine(url)
    with engine.begin() as connection:
        _without_foreign_keys(connection)
        connection.execute(
            sa.text(
                "INSERT INTO runs (id, thread_id, project_id, number, started_by, workflow_name,"
                " workflow_version, status, current_stage, iteration_count, run_config_json,"
                " usage_json, step_count, last_event_id, input_json, created_at, updated_at)"
                " VALUES (:id, :thread, :project, 1, :user, 'main', 1, 'succeeded', 'done', 0,"
                " :empty, :empty, 2, 0, :empty, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ).bindparams(*_ids("id", "thread", "project", "user")),
            {"id": run, "thread": thread, "project": project, "user": user, "empty": b"{}"},
        )
        for sequence, (step_id, usage) in enumerate(
            ((step, b'{"input_tokens": 7, "cost_usd": 0.25}'), (idle_step, b"{}")), start=1
        ):
            connection.execute(
                sa.text(
                    "INSERT INTO run_steps (id, run_id, sequence, node, stage, status, iteration,"
                    " llm_calls, usage_json, produced_json, notes_json, agent_role, model_id,"
                    " started_at) VALUES (:id, :run, :sequence, 'writer', 'draft', 'succeeded', 0,"
                    " 1, :usage, :empty, :empty, 'writer', 'model-a', CURRENT_TIMESTAMP)"
                ).bindparams(*_ids("id", "run")),
                {"id": step_id, "run": run, "sequence": sequence, "usage": usage, "empty": b"[]"},
            )
        connection.execute(
            sa.text(
                "INSERT INTO assistant_turns (id, user_id, project_id, thread_id, kind, model_id,"
                " usage_json, created_at) VALUES (:id, :user, :project, :thread, 'workflow',"
                " 'model-b', :usage, CURRENT_TIMESTAMP)"
            ).bindparams(*_ids("id", "user", "project", "thread")),
            {
                "id": turn,
                "user": user,
                "project": project,
                "thread": thread,
                "usage": b'{"output_tokens": 3, "cost_usd": 0.5}',
            },
        )

    command.upgrade(config, "head")

    with engine.connect() as connection:
        entries = connection.execute(
            sa.text(
                "SELECT source, source_id, user_id, agent_role, model_id, input_tokens,"
                " output_tokens, cost_usd FROM cost_entries ORDER BY source DESC"
            ).columns(source_id=sa.Uuid(), user_id=sa.Uuid())
        ).all()
    assert [tuple(entry) for entry in entries] == [
        ("run_step", step, user, "writer", "model-a", 7, 0, 0.25),
        ("assistant_reply", turn, user, "assistant", "model-b", 0, 3, 0.5),
    ]


def test_the_budget_of_a_user_moves_to_the_budgets_and_back(
    database: tuple[Config, str],
) -> None:
    config, url = database
    command.upgrade(config, "b4e8d2a6c931")
    careful, free = uuid.uuid4(), uuid.uuid4()
    engine = sa.create_engine(url)
    with engine.begin() as connection:
        users = ((careful, "a@example.com", 12.5), (free, "b@example.com", None))
        for user, email, budget in users:
            connection.execute(
                sa.text(
                    "INSERT INTO users (id, email, display_name, role, status, monthly_budget_usd,"
                    " created_at, updated_at) VALUES (:id, :email, 'A', 'user', 'active', :budget,"
                    " CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ).bindparams(*_ids("id")),
                {"id": user, "email": email, "budget": budget},
            )

    command.upgrade(config, "c7f3a9d2e514")
    with engine.connect() as connection:
        budgets = connection.execute(
            sa.text("SELECT user_id, period, limit_usd FROM budgets").columns(user_id=sa.Uuid())
        ).all()
    command.downgrade(config, "b4e8d2a6c931")
    with engine.connect() as connection:
        restored = connection.execute(
            sa.text("SELECT id, monthly_budget_usd FROM users ORDER BY email").columns(id=sa.Uuid())
        ).all()

    assert [tuple(budget) for budget in budgets] == [(careful, "month", 12.5)]
    assert [tuple(user) for user in restored] == [(careful, 12.5), (free, None)]


_PROJECT_TABLES = ("projects", "threads", "messages", "source_documents", "exports")
SOME_TIME = datetime(2026, 1, 1, tzinfo=UTC).replace(tzinfo=None)


def _table(connection: sa.Connection, name: str) -> sa.Table:
    """The table as the database has it, with its ids typed as ids: SQLite reports them as text."""
    reflected = sa.Table(name, sa.MetaData(), autoload_with=connection)
    return sa.Table(
        name,
        sa.MetaData(),
        *(
            sa.Column(
                column.name,
                sa.Uuid() if column.name == "id" or column.name.endswith("_id") else column.type,
                nullable=column.nullable,
                server_default=column.server_default,
            )
            for column in reflected.columns
        ),
    )


def _tables(connection: sa.Connection, names: tuple[str, ...]) -> dict[str, sa.Table]:
    return {name: _table(connection, name) for name in names}


def _insert(connection: sa.Connection, table_name: str, **values: object) -> uuid.UUID:
    """Insert a row that fills each required column the test leaves out with a value of its type,
    and return its id."""
    table = _table(connection, table_name)
    filler: dict[type[sa.types.TypeEngine[Any]], object] = {
        sa.Uuid: uuid.uuid4(),
        sa.String: "x",
        sa.Text: "x",
        sa.Integer: 0,
        sa.Float: 0.0,
        sa.Boolean: False,
        sa.DateTime: SOME_TIME,
        sa.LargeBinary: b"{}",
    }
    row_id = uuid.uuid4()
    row: dict[str, object] = {"id": row_id, **values}
    for column in table.columns:
        if column.name not in row and not column.nullable and column.server_default is None:
            row[column.name] = next(
                value for kind, value in filler.items() if isinstance(column.type, kind)
            )
    connection.execute(table.insert().values(row))
    return row_id


def test_a_deleted_project_is_erased_with_its_data_and_its_files_are_queued(
    database: tuple[Config, str],
) -> None:
    config, url = database
    command.upgrade(config, "c7f3a9d2e514")
    engine = sa.create_engine(url)
    with engine.begin() as connection:
        _without_foreign_keys(connection)
        owner = _insert(connection, "users")
        gone = _insert(connection, "projects", owner_id=owner, deleted_at=SOME_TIME)
        kept = _insert(connection, "projects", owner_id=owner, deleted_at=None)
        for project, key in ((gone, "gone"), (kept, "kept")):
            thread = _insert(connection, "threads", project_id=project)
            _insert(connection, "messages", thread_id=thread)
            document = _insert(connection, "source_documents", project_id=project)
            _insert(
                connection,
                "document_versions",
                document_id=document,
                storage_key=f"{key}-document.bin",
            )
            _insert(connection, "exports", project_id=project, storage_key=f"{key}-export.bin")

    command.upgrade(config, "head")

    with engine.connect() as connection:
        counts = {
            name: connection.execute(sa.select(sa.func.count()).select_from(table)).scalar_one()
            for name, table in _tables(connection, _PROJECT_TABLES).items()
        }
        jobs = connection.execute(sa.text("SELECT kind, payload_json FROM jobs")).all()
    assert counts == {
        "projects": 1,
        "threads": 1,
        "messages": 1,
        "source_documents": 1,
        "exports": 1,
    }
    assert sorted((kind, json.loads(payload)["keys"]) for kind, payload in jobs) == [
        ("delete_document_files", ["gone-document.bin"]),
        ("delete_export_files", ["gone-export.bin"]),
    ]
