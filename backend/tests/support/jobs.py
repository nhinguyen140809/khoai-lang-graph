"""A database with the table of the jobs, for the tests of the queue and the worker."""

from __future__ import annotations

from typing import TYPE_CHECKING

import sqlalchemy as sa

from khoailanggraph.shared.database.db import Base, make_sync_engine, make_sync_session_factory
from khoailanggraph.shared.jobs import JobKind, enqueue
from khoailanggraph.shared.jobs.models import JobRow
from khoailanggraph.shared.settings import DatabaseSettings
from support.postgres import database_for_test

if TYPE_CHECKING:
    from pathlib import Path
    from uuid import UUID

    from sqlalchemy import Engine

KIND = JobKind("sample")


def jobs_engine(folder: Path) -> Engine:
    url = database_for_test(f"sqlite:///{folder / 'jobs.db'}")
    engine = make_sync_engine(DatabaseSettings(database_url=url))
    Base.metadata.create_all(engine, tables=[Base.metadata.tables[JobRow.__tablename__]])
    return engine


def add_job(engine: Engine, kind: JobKind = KIND, **payload: object) -> UUID:
    with make_sync_session_factory(engine).begin() as session:
        return enqueue(session, kind, payload)


def rows(engine: Engine) -> list[JobRow]:
    with make_sync_session_factory(engine)() as session:
        return list(session.scalars(sa.select(JobRow).order_by(JobRow.created_at)))
