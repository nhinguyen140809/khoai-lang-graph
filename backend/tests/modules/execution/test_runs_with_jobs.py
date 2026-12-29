"""The recovery at start leaves alone every run that has a job, of a walk or of a reply."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

from khoailanggraph.modules.execution.application.replies.reply_job import ReplyJob
from khoailanggraph.modules.execution.infrastructure.job_kinds import REPLY_JOB, RUN_JOB
from khoailanggraph.modules.execution.infrastructure.replies.reply_jobs import reply_payload
from khoailanggraph.modules.execution.infrastructure.run_recovery import runs_with_jobs
from khoailanggraph.modules.execution.infrastructure.walk.run_jobs import run_payload
from khoailanggraph.modules.runs import RunChoices
from khoailanggraph.modules.threads import MessageId
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from khoailanggraph.shared.types.user_id import parse_user_id
from support.jobs import add_job, jobs_engine

if TYPE_CHECKING:
    from pathlib import Path


def test_the_runs_of_walk_jobs_and_of_reply_jobs_have_a_job(tmp_path: Path) -> None:
    engine = jobs_engine(tmp_path)
    walked, replying, alone = RunId(uuid4()), RunId(uuid4()), RunId(uuid4())
    reply = ReplyJob(
        user_id=parse_user_id(str(uuid4())),
        message_id=MessageId(uuid4()),
        run_id=replying,
        choices=RunChoices(),
    )
    add_job(engine, RUN_JOB, **run_payload(walked))
    add_job(engine, REPLY_JOB, **reply_payload(reply))

    with make_sync_session_factory(engine)() as session:
        found = runs_with_jobs(session)

    assert found == {walked, replying}
    assert alone not in found
    engine.dispose()
