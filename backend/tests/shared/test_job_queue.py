"""Jobs are handed to one worker at a time, and a worker that lost a job changes nothing."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest

from khoailanggraph.shared.database.db import SQLITE, make_sync_session_factory
from khoailanggraph.shared.jobs import (
    JobKind,
    LeaseLostError,
    SqlJobQueue,
    enqueue,
    enqueue_claimed,
)
from khoailanggraph.shared.jobs.models import JobStatus
from khoailanggraph.shared.time.system_clock import utcnow
from support.jobs import KIND, add_job, jobs_engine, rows

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from sqlalchemy import Engine

    from khoailanggraph.shared.jobs import Claim

LEASE = timedelta(minutes=1)
# A lease that has run out when it is given: the worker went silent.
NO_LEASE = timedelta(0)


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = jobs_engine(tmp_path)
    yield engine
    engine.dispose()


@pytest.fixture
def queue(engine: Engine) -> SqlJobQueue:
    return SqlJobQueue(engine)


def _claim(queue: SqlJobQueue, lease: timedelta = LEASE, owner: str = "one") -> Claim:
    claim = queue.claim([KIND], owner, lease)
    assert claim is not None
    return claim


def test_a_job_is_claimed_once_with_its_payload(engine: Engine, queue: SqlJobQueue) -> None:
    job = add_job(engine, subject="first")

    claim = _claim(queue)

    assert (claim.job_id, claim.kind, claim.payload) == (job, KIND, {"subject": "first"})
    assert (claim.attempt, claim.failures) == (1, 0)
    assert queue.claim([KIND], "two", LEASE) is None


def test_a_job_of_a_transaction_that_is_undone_never_exists(
    engine: Engine, queue: SqlJobQueue
) -> None:
    with make_sync_session_factory(engine)() as session:
        enqueue(session, KIND, {})
        session.flush()
        session.rollback()

    assert queue.claim([KIND], "one", LEASE) is None


def test_jobs_are_claimed_in_the_order_they_came_and_by_kind(
    engine: Engine, queue: SqlJobQueue
) -> None:
    add_job(engine, JobKind("other"))
    first, second = add_job(engine), add_job(engine)

    assert [_claim(queue).job_id, _claim(queue).job_id] == [first, second]
    assert queue.claim([KIND], "one", LEASE) is None


def test_workers_that_claim_together_never_get_the_same_job(
    engine: Engine, queue: SqlJobQueue
) -> None:
    jobs = {add_job(engine) for _ in range(30)}

    def claim_all(owner: str) -> list[Claim]:
        claims = []
        while (claim := queue.claim([KIND], owner, LEASE)) is not None:
            claims.append(claim)
        return claims

    with ThreadPoolExecutor(5) as pool:
        claims = [claim for part in pool.map(claim_all, "abcde") for claim in part]

    assert len(claims) == len(jobs)
    assert {claim.job_id for claim in claims} == jobs


def test_a_job_whose_worker_went_silent_is_claimed_again(
    engine: Engine, queue: SqlJobQueue
) -> None:
    job = add_job(engine)
    former = _claim(queue, NO_LEASE)

    claim = _claim(queue, owner="two")

    assert (claim.job_id, claim.attempt, claim.failures) == (job, 2, 1)
    assert not queue.renew(former, LEASE)
    assert not queue.release(former)
    assert not queue.retry(former, "late", NO_LEASE)
    assert not queue.give_up(former, "late")
    assert not queue.complete(former)
    assert queue.complete(claim)
    assert rows(engine) == []


def test_a_renewed_lease_keeps_the_job(engine: Engine, queue: SqlJobQueue) -> None:
    add_job(engine)
    claim = _claim(queue, NO_LEASE)

    assert queue.renew(claim, LEASE)

    assert queue.claim([KIND], "two", LEASE) is None


def test_a_job_given_back_is_free_at_once_and_has_not_failed(
    engine: Engine, queue: SqlJobQueue
) -> None:
    add_job(engine)

    assert queue.release(_claim(queue))

    again = _claim(queue)
    assert (again.attempt, again.failures) == (2, 0)


def test_a_failed_job_waits_before_it_is_tried_again(engine: Engine, queue: SqlJobQueue) -> None:
    add_job(engine)
    assert queue.retry(_claim(queue), "no answer", LEASE)
    assert queue.claim([KIND], "one", LEASE) is None, "the wait has not passed"

    add_job(engine)
    assert queue.retry(_claim(queue), "no answer", NO_LEASE)
    assert _claim(queue).failures == 1


def test_a_job_given_up_stays_with_its_error_and_is_not_claimed(
    engine: Engine, queue: SqlJobQueue
) -> None:
    add_job(engine)

    assert queue.give_up(_claim(queue), "broken")

    assert queue.claim([KIND], "one", LEASE) is None
    [row] = rows(engine)
    assert (row.status, row.last_error) == (JobStatus.FAILED, "broken")


def test_a_former_worker_cannot_commit(engine: Engine, queue: SqlJobQueue) -> None:
    add_job(engine)
    former = _claim(queue, NO_LEASE)
    sessions = make_sync_session_factory(engine)
    with sessions() as session:
        former.guard(session)
        enqueue(session, JobKind("written while it held the job"), {})
        session.commit()
        _claim(queue, owner="two")

        enqueue(session, JobKind("written too late"), {})
        with pytest.raises(LeaseLostError):
            session.commit()
        session.rollback()

    assert [row.kind for row in rows(engine)] == [KIND, "written while it held the job"]


def test_a_job_is_due_at_once_whatever_the_clock_of_its_writer_says(
    engine: Engine, queue: SqlJobQueue
) -> None:
    if engine.dialect.name == SQLITE:
        pytest.skip("a file has the one clock of its machine")
    ahead = utcnow() + timedelta(hours=1)
    with (
        patch("khoailanggraph.shared.jobs.queue.utcnow", lambda: ahead),
        patch("khoailanggraph.shared.jobs.models.utcnow", lambda: ahead),
    ):
        add_job(engine)

    assert queue.claim([KIND], "a worker", timedelta(minutes=1)) is not None


def _owned(engine: Engine, lease: timedelta) -> Claim:
    with make_sync_session_factory(engine).begin() as session:
        return enqueue_claimed(session, KIND, {"subject": "owned"}, "owner", lease)


def test_a_job_that_its_writer_owns_is_claimed_by_no_other_worker_while_its_lease_lasts(
    engine: Engine, queue: SqlJobQueue
) -> None:
    owned = _owned(engine, LEASE)

    assert queue.claim([KIND], "two", LEASE) is None
    assert queue.renew(owned, LEASE)
    assert queue.complete(owned)
    assert rows(engine) == []


def test_a_job_whose_owner_went_silent_is_claimed_by_another_worker_as_a_failed_attempt(
    engine: Engine, queue: SqlJobQueue
) -> None:
    owned = _owned(engine, NO_LEASE)

    taken = _claim(queue, owner="two")

    assert (taken.job_id, taken.payload) == (owned.job_id, {"subject": "owned"})
    assert (taken.attempt, taken.failures) == (2, 1)
    assert not queue.complete(owned), "the silent owner changes nothing any more"
