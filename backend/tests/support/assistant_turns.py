"""A worker for the answers of the assistant, for the tests that have runs walked by a worker."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import TYPE_CHECKING

from khoailanggraph.features.runs import ASSISTANT_TURN_JOB, job_handlers
from khoailanggraph.main import container_of
from khoailanggraph.platform.jobs import SqlJobQueue

if TYPE_CHECKING:
    from fastapi import FastAPI

    from khoailanggraph.platform.jobs import Claim, JobHandler

LEASE = timedelta(minutes=5)


def assistant_turn_handler(app: FastAPI) -> JobHandler:
    return job_handlers(container_of(app).sync_engine(), container_of(app).settings())[
        ASSISTANT_TURN_JOB
    ]


def claim_assistant_turn(app: FastAPI, lease: timedelta = LEASE) -> Claim | None:
    return SqlJobQueue(container_of(app).sync_engine()).claim([ASSISTANT_TURN_JOB], "worker", lease)


async def do_assistant_turns(app: FastAPI) -> int:
    """Do the answers that wait; returns how many there were."""
    done = 0
    while (claim := claim_assistant_turn(app)) is not None:
        # A handler has an event loop of its own, so it is not called on the one of the test.
        await asyncio.to_thread(assistant_turn_handler(app).run, claim)
        assert SqlJobQueue(container_of(app).sync_engine()).complete(claim)
        done += 1
    return done
