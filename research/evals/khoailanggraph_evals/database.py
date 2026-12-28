"""The database that the runs of an experiment share.

When the backend of this machine names a PostgreSQL database, every run of an experiment writes to
one database of that server, made and migrated before the first run. Each run signs up a user of
its own and works in projects of its own, so the runs that go at the same time share no rows; the
database stays after the runs, for a look at what they wrote. Without PostgreSQL, each run keeps a
SQLite file in its folder.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from typing import TYPE_CHECKING

import sqlalchemy as sa

from khoailanggraph.shared.database.db import POSTGRES_DRIVER
from khoailanggraph.shared.settings.env import env_value
from khoailanggraph_evals.paths import BACKEND

if TYPE_CHECKING:
    from pathlib import Path

# The start of the name of every database of an experiment, so that they are easy to tell apart.
NAME_PREFIX = "khoai_eval_"
# The longest name of a database that PostgreSQL keeps whole.
MAX_NAME_LENGTH = 63
# The characters of a digest that end a name cut to fit.
DIGEST_LENGTH = 8
POSTGRES_BACKEND = "postgresql"


def database_name(output: Path) -> str:
    """The name of the database of the results in `output`, made of the experiment folder."""
    relative = output.relative_to(output.parents[1]) if len(output.parents) > 1 else output
    words = re.sub(r"[^a-z0-9]+", "_", str(relative).lower()).strip("_")
    name = NAME_PREFIX + words
    if len(name) <= MAX_NAME_LENGTH:
        return name
    digest = hashlib.sha256(words.encode()).hexdigest()[:DIGEST_LENGTH]
    return f"{name[: MAX_NAME_LENGTH - DIGEST_LENGTH - 1]}_{digest}"


def postgres_server() -> sa.URL | None:
    """The PostgreSQL server of the backend of this machine; None when it uses another database."""
    value = env_value("DATABASE_URL")
    if not value:
        return None
    url = sa.make_url(value)
    if url.get_backend_name() != POSTGRES_BACKEND:
        return None
    return url.set(drivername=POSTGRES_DRIVER)


def prepare_database(output: Path) -> str | None:
    """Make the database of the experiment when it is missing and bring it to the last migration;
    returns its address, or None when the runs keep SQLite files."""
    server = postgres_server()
    if server is None:
        return None
    name = database_name(output)
    engine = sa.create_engine(
        server.set(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=sa.NullPool
    )
    with engine.connect() as connection:
        exists = connection.execute(
            sa.text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": name}
        ).first()
        if exists is None:
            connection.execute(sa.text(f'CREATE DATABASE "{name}"'))
    url = server.set(database=name).render_as_string(hide_password=False)
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        env={**os.environ, "DATABASE_URL": url},  # noqa: TID251 - handed on to the process
        check=True,
        capture_output=True,
    )
    return url
