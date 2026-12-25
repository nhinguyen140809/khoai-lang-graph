"""The Alembic revisions build the schema of the models, and carry old data over."""

from __future__ import annotations

import os
import uuid
from typing import TYPE_CHECKING, Any

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from khoailanggraph.composition import table_registry  # noqa: F401 - registers the tables
from khoailanggraph.shared.database.db import Base
from khoailanggraph.shared.settings import get_settings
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
