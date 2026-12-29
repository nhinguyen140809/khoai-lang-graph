#!/usr/bin/env python
"""Seed the dev database with the demo user, the four projects of the frontend
fixtures, and one full workflow run for the Mentor platform, so the web app
opens on real data instead of an empty list.

    uv run python scripts/seed_demo.py [--reset]

The data matches the ids of `frontend/src/mocks/mock-ids.constants.ts` so the
API answers look exactly like what the mock server served: user
linh.pham@example.com, projects 90aa-0001 to -0004, the mentor platform's main
thread 7f3a-0001. Running the workflow once writes its artifacts, items,
steps and events, and the run row is marked succeeded, so the status bar shows
"Run 1: done" until the user starts their own run.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import func, select

import khoailanggraph.composition.table_registry  # noqa: F401 - registers every table
from khoailanggraph.composition.process_container import ProcessContainer
from khoailanggraph.composition.settings import Settings, get_settings
from khoailanggraph.modules.accounts.infrastructure import tables as account_tables
from khoailanggraph.modules.accounts.infrastructure.credentials.password_hashing import (
    Argon2PasswordHasher,
)
from khoailanggraph.modules.execution.infrastructure.walk.run_execution import RunExecution
from khoailanggraph.modules.projects.infrastructure import tables as project_models
from khoailanggraph.modules.runs.infrastructure import service as runs_service
from khoailanggraph.modules.runs.infrastructure import tables as run_models
from khoailanggraph.modules.threads.infrastructure import tables as thread_models
from khoailanggraph.modules.workflow import latest_definition
from khoailanggraph.shared.database.db import (
    Base,
    ensure_schema,
    make_async_engine,
    make_session_factory,
    make_sync_engine,
    make_sync_session_factory,
)
from khoailanggraph.shared.kernel.aggregate_ids import RunId

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncEngine

# The scripted storyline lives with the test doubles (the test suite is its
# other consumer); the seed reaches them through the tests directory.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))

from support.hermetic import install_fake_provider

HASHER = Argon2PasswordHasher()

DEMO_USER_ID = UUID("11b70000-0000-4000-8000-000000000001")
PROJECT_IDS = {
    "mentor": UUID("90aa0000-0000-4000-8000-000000000001"),
    "campus": UUID("90aa0000-0000-4000-8000-000000000002"),
    "library": UUID("90aa0000-0000-4000-8000-000000000003"),
    "laundry": UUID("90aa0000-0000-4000-8000-000000000004"),
}
MENTOR_THREAD_ID = UUID("7f3a0000-0000-4000-8000-000000000001")
MENTOR_RUN_ID = RunId(UUID("5f2d0000-0000-4000-8000-000000000001"))
DEMO_INTENT = "I want to build an online platform for university students to find mentors."
# The view that the demo user has chosen, so that the app does not ask for it first.
DEMO_VIEW = "user"
DEMO_PASSWORD = "secret"  # noqa: S105 - demo credentials are public

PROJECTS = [
    (
        "mentor",
        "Mentor platform",
        "An online platform where university students find mentors.",
        "2026-10-06T08:41:12Z",
        "active",
    ),
    (
        "campus",
        "Campus food ordering",
        "Order food from campus canteens ahead of time.",
        "2026-10-05T16:20:00Z",
        "active",
    ),
    (
        "library",
        "Library booking",
        "Book study rooms in the university library.",
        "2026-10-03T10:12:00Z",
        "active",
    ),
    (
        "laundry",
        "Dorm laundry booking",
        "Book washing machines in the dorm laundry.",
        "2026-09-20T09:00:00Z",
        "archived",
    ),
]


async def wipe(engine: AsyncEngine) -> None:
    """Drop every table, so that the tables made again have the columns of the models of now: a
    database file from before a change of the schema would lack them."""
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
    print("database reset")


async def seed(reset: bool, settings: Settings) -> None:  # noqa: FBT001 - older than the rule
    engine = make_async_engine(settings.database)
    if reset:
        await wipe(engine)
    await ensure_schema(engine)
    factory = make_session_factory(engine)
    sync_engine = make_sync_engine(settings.database)

    async with factory() as session:
        existing = await session.scalar(select(func.count()).select_from(account_tables.UserRow))
        if existing and not reset:
            print("database already seeded; use --reset to wipe and start over")
            return

        user = account_tables.UserRow(
            id=DEMO_USER_ID,
            email="linh.pham@example.com",
            password_hash=HASHER.hash_password(DEMO_PASSWORD),
            display_name="Linh Pham",
        )
        session.add(user)
        # No relationship tells the session that the other rows point at the user, so without this
        # it may insert them first.
        await session.flush()
        session.add(account_tables.UserSettingsRow(user_id=DEMO_USER_ID, preferred_view=DEMO_VIEW))
        for key, name, description, stamp, status in PROJECTS:
            session.add(
                project_models.ProjectRow(
                    id=PROJECT_IDS[key],
                    owner_id=DEMO_USER_ID,
                    name=name,
                    description=description,
                    status=status,
                    last_activity_at=datetime.fromisoformat(stamp.replace("Z", "+00:00")),  # noqa: FURB162 - older than the rule
                )
            )
        await session.flush()
        session.add(
            thread_models.ThreadRow(
                id=MENTOR_THREAD_ID,
                project_id=PROJECT_IDS["mentor"],
                created_by=DEMO_USER_ID,
                title="Main thread",
            )
        )
        await session.commit()
    await engine.dispose()

    # The seed replays the scripted Mentor platform storyline by design
    # (fixtures of the frontend), whatever gateway keys the machine carries:
    # install the fake provider and the fixture corpus at the same seams
    # the test suite uses, then walk the workflow once.
    install_fake_provider()
    config = {
        "models": runs_service.role_models(),
        "review_checkpoints": [],
        "output_language": "en",
        "max_steps": 400,
        "max_cost_usd": None,
        "parameters": latest_definition().run_defaults_rules.run_parameter_defaults(),
    }
    with make_sync_session_factory(sync_engine)() as session:
        message = thread_models.MessageRow(
            thread_id=MENTOR_THREAD_ID,
            sequence=1,
            run_id=MENTOR_RUN_ID,
            author="user",
            content=DEMO_INTENT,
            delivery="started_run",
        )
        session.add(message)
        session.flush()
        project = session.get_one(project_models.ProjectRow, PROJECT_IDS["mentor"])
        project.initial_message_id = message.id
        session.add(
            run_models.RunRow(
                id=MENTOR_RUN_ID,
                thread_id=MENTOR_THREAD_ID,
                project_id=PROJECT_IDS["mentor"],
                number=1,
                started_by=DEMO_USER_ID,
                workflow_name=latest_definition().name,
                workflow_version=latest_definition().version,
                status="queued",
                current_stage="planning",
                run_config_json=json.dumps(config).encode("utf-8"),
            )
        )
        session.commit()
    # The container stays open while the run walks, since the stores that it opens close with it.
    container = ProcessContainer(settings=settings)
    container.init_resources()
    try:
        # A reset makes the tables again, but the saver keeps its states apart from them: the
        # states that an earlier seed kept for the demo run are forgotten, so that the run walks
        # from its start.
        definition = latest_definition()
        container.workflow_graphs().checkpoints_of(definition.name, definition.version).forget(
            MENTOR_RUN_ID
        )
        RunExecution(sync_engine, MENTOR_RUN_ID, container.run_job_dependencies()).execute()
    finally:
        container.shutdown_resources()
    sync_engine.dispose()
    print("seed complete: linh.pham@example.com / secret; run 1 for «Mentor platform»")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reset", action="store_true", help="drop the tables and make them again before seeding"
    )
    args = parser.parse_args()
    asyncio.run(seed(args.reset, get_settings()))


if __name__ == "__main__":
    main()
