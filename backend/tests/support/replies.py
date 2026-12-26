"""A worker for the answers of the assistant, for the tests that have runs walked by a worker."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import TYPE_CHECKING

from khoailanggraph.composition.container import container_of
from khoailanggraph.modules.execution.adapters import REPLY_JOB
from khoailanggraph.shared.jobs import SqlJobQueue
from support.app import job_handlers_of

if TYPE_CHECKING:
    from fastapi import FastAPI

    from khoailanggraph.shared.jobs import Claim, JobHandler

LEASE = timedelta(minutes=5)


def reply_handler(app: FastAPI) -> JobHandler:
    return job_handlers_of(app)[REPLY_JOB]


def claim_reply(app: FastAPI, lease: timedelta = LEASE) -> Claim | None:
    return SqlJobQueue(container_of(app).sync_engine()).claim([REPLY_JOB], "worker", lease)


async def do_replies(app: FastAPI) -> int:
    """Do the answers that wait; returns how many there were."""
    done = 0
    while (claim := claim_reply(app)) is not None:
        # A handler has an event loop of its own, so it is not called on the one of the test.
        await asyncio.to_thread(reply_handler(app).run, claim)
        assert SqlJobQueue(container_of(app).sync_engine()).complete(claim)
        done += 1
    return done
