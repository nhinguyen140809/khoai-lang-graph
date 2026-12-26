"""erase the projects that were deleted before a deletion erased them, and drop deleted_at

Revision ID: d9b3f6a1c274
Revises: c7f3a9d2e514
Create Date: 2026-12-26 10:00:00.000000
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "d9b3f6a1c274"
down_revision: str | None = "c7f3a9d2e514"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The jobs that delete stored files; the kinds are those of the documents and of the exports.
_DOCUMENT_FILES_JOB = "delete_document_files"
_EXPORT_FILES_JOB = "delete_export_files"


_ID = "id"


def _is_id(column: str) -> bool:
    return column == _ID or column.endswith("_id")


def _table(name: str, *columns: str) -> sa.TableClause:
    """A table with the columns the migration reads; ids are typed as ids."""
    return sa.table(
        name,
        *(sa.column(column, sa.Uuid() if _is_id(column) else sa.String()) for column in columns),
    )


_PROJECTS = sa.table("projects", sa.column("id", sa.Uuid()), sa.column("deleted_at", sa.DateTime()))
_DELETED_PROJECTS = sa.select(_PROJECTS.c.id).where(_PROJECTS.c.deleted_at.is_not(None))

_JOBS = sa.table(
    "jobs",
    sa.column("id", sa.Uuid()),
    sa.column("kind", sa.String()),
    sa.column("payload_json", sa.LargeBinary()),
    sa.column("status", sa.String()),
    sa.column("attempt", sa.Integer()),
    sa.column("failures", sa.Integer()),
    sa.column("available_at", sa.DateTime()),
    sa.column("created_at", sa.DateTime()),
)


def _of_deleted_project(table: sa.TableClause) -> sa.ColumnElement[bool]:
    return table.c.project_id.in_(_DELETED_PROJECTS)


def _ids_of_deleted(table: sa.TableClause) -> sa.Select[tuple[uuid.UUID]]:
    return sa.select(table.c.id).where(_of_deleted_project(table))


def _file_deletion_job(kind: str, keys: Sequence[str]) -> dict[str, object]:
    now = datetime.now(UTC).replace(tzinfo=None)  # noqa: TID251 - a migration reads no code of the app
    return {
        "id": uuid.uuid4(),  # noqa: TID251 - a migration reads no code of the app
        "kind": kind,
        "payload_json": json.dumps({"keys": sorted(keys)}).encode(),
        "status": "queued",
        "attempt": 0,
        "failures": 0,
        "available_at": now,
        "created_at": now,
    }


def _queue_file_deletions(bind: sa.Connection) -> None:
    documents = _table("source_documents", "id", "project_id")
    versions = _table("document_versions", "document_id", "storage_key")
    exports = _table("exports", "project_id", "storage_key")
    document_keys = bind.execute(
        sa.select(versions.c.storage_key).where(
            versions.c.document_id.in_(_ids_of_deleted(documents))
        )
    ).scalars()
    export_keys = bind.execute(
        sa.select(exports.c.storage_key).where(
            _of_deleted_project(exports), exports.c.storage_key.is_not(None)
        )
    ).scalars()
    jobs = [
        _file_deletion_job(kind, keys)
        for kind, keys in (
            (_DOCUMENT_FILES_JOB, list(document_keys)),
            (_EXPORT_FILES_JOB, list(export_keys)),
        )
        if keys
    ]
    if jobs:
        op.bulk_insert(_JOBS, jobs)


def _erase_deleted_projects(bind: sa.Connection) -> None:
    """Delete the rows of every module that belong to a deleted project, children before the rows
    they refer to; the same rows that the erasers of a deletion delete."""
    runs = _table("runs", "id", "project_id")
    for name in ("human_decisions", "interrupts", "directives", "run_events", "run_steps"):
        child = _table(name, "run_id")
        bind.execute(sa.delete(child).where(child.c.run_id.in_(_ids_of_deleted(runs))))
    items = _table("artifact_items", "id", "project_id")
    artifacts = _table("artifacts", "id", "project_id")
    threads = _table("threads", "id", "project_id")
    messages = _table("messages", "thread_id")
    item_revisions = _table("item_revisions", "item_id")
    artifact_revisions = _table("artifact_revisions", "artifact_id")
    documents = _table("source_documents", "id", "project_id")
    versions = _table("document_versions", "document_id")
    bind.execute(sa.delete(runs).where(_of_deleted_project(runs)))
    for name in ("trace_links", "assistant_turns"):
        owned = _table(name, "project_id")
        bind.execute(sa.delete(owned).where(_of_deleted_project(owned)))
    bind.execute(
        sa.delete(item_revisions).where(item_revisions.c.item_id.in_(_ids_of_deleted(items)))
    )
    bind.execute(
        sa.delete(artifact_revisions).where(
            artifact_revisions.c.artifact_id.in_(_ids_of_deleted(artifacts))
        )
    )
    for table in (items, artifacts):
        bind.execute(sa.delete(table).where(_of_deleted_project(table)))
    key_counters = _table("project_key_counters", "project_id")
    bind.execute(sa.delete(key_counters).where(_of_deleted_project(key_counters)))
    bind.execute(sa.delete(messages).where(messages.c.thread_id.in_(_ids_of_deleted(threads))))
    bind.execute(sa.delete(threads).where(_of_deleted_project(threads)))
    bind.execute(sa.delete(versions).where(versions.c.document_id.in_(_ids_of_deleted(documents))))
    bind.execute(sa.delete(documents).where(_of_deleted_project(documents)))
    exports = _table("exports", "project_id")
    bind.execute(sa.delete(exports).where(_of_deleted_project(exports)))
    bind.execute(sa.delete(_PROJECTS).where(_PROJECTS.c.deleted_at.is_not(None)))


def upgrade() -> None:
    """Queue the deletion of the files of the projects that were soft deleted, erase their rows,
    and drop the column that marked them."""
    bind = op.get_bind()
    _queue_file_deletions(bind)
    _erase_deleted_projects(bind)
    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.drop_column("deleted_at")


def downgrade() -> None:
    """Bring the column back, empty: the erased projects do not come back."""
    with op.batch_alter_table("projects", schema=None) as batch_op:
        batch_op.add_column(sa.Column("deleted_at", sa.DateTime(), nullable=True))
