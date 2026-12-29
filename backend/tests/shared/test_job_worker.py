"""A worker does the jobs it finds, some at a time, and loses none when one fails or it stops."""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from typing import TYPE_CHECKING

import pytest

from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.jobs import JobHandler, JobKind, SqlJobQueue, Worker, WorkerLimits
from khoailanggraph.shared.jobs.models import JobStatus
from support.jobs import KIND, add_job, jobs_engine, rows

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from sqlalchemy import Engine

    from khoailanggraph.shared.jobs import Claim

PATIENCE = 10.0
SOON = timedelta(milliseconds=20)


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = jobs_engine(tmp_path)
    yield engine
    engine.dispose()


class FakeHandler(JobHandler):
    """Notes what it was given, and does what the test says."""

    def __init__(self, work: Callable[[Claim], None] = lambda _claim: None) -> None:
        self.work = work
        self.started: list[Claim] = []
        self.given_up: list[tuple[Claim, str]] = []

    def run(self, claim: Claim) -> None:
        self.started.append(claim)
        self.work(claim)

    def gave_up(self, claim: Claim, error: str) -> None:
        self.given_up.append((claim, error))


def _limits(
    concurrency: int = 2,
    lease: timedelta = timedelta(seconds=30),
    stop: timedelta = timedelta(seconds=PATIENCE),
) -> WorkerLimits:
    return WorkerLimits(
        concurrency={KIND: concurrency},
        lease=lease,
        poll_interval=SOON,
        max_failures=2,
        retry_delay=SOON,
        shutdown_timeout=stop,
    )


@contextmanager
def _working(
    engine: Engine, handler: FakeHandler, limits: WorkerLimits | None = None
) -> Iterator[Worker]:
    worker = Worker(SqlJobQueue(engine), {KIND: handler}, limits or _limits())
    thread = threading.Thread(target=worker.run, daemon=True)
    thread.start()
    try:
        yield worker
    finally:
        worker.stop()
        thread.join(PATIENCE)
        assert not thread.is_alive(), "the worker stops when it is told to"


def _wait_for(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + PATIENCE
    while not condition():
        assert time.monotonic() < deadline, "the worker did not get there"
        time.sleep(0.01)


def test_every_job_is_done_once_and_leaves_the_queue(engine: Engine) -> None:
    jobs = {add_job(engine) for _ in range(6)}
    handler = FakeHandler()

    with _working(engine, handler):
        _wait_for(lambda: not rows(engine))

    assert sorted(claim.job_id for claim in handler.started) == sorted(jobs)


def test_no_more_jobs_run_at_once_than_the_limit(engine: Engine) -> None:
    for _ in range(5):
        add_job(engine)
    lock, running, most = threading.Lock(), 0, 0

    def work(_claim: Claim) -> None:
        nonlocal running, most
        with lock:
            running += 1
            most = max(most, running)
        time.sleep(0.05)
        with lock:
            running -= 1

    with _working(engine, FakeHandler(work), _limits(concurrency=2)):
        _wait_for(lambda: not rows(engine))

    assert most == 2


def test_a_job_that_fails_is_tried_again(engine: Engine) -> None:
    add_job(engine)

    def work(claim: Claim) -> None:
        if claim.attempt == 1:
            raise ConnectionError

    handler = FakeHandler(work)
    with _working(engine, handler):
        _wait_for(lambda: not rows(engine))

    assert [(claim.attempt, claim.failures) for claim in handler.started] == [(1, 0), (2, 1)]
    assert handler.given_up == []


def test_a_job_that_keeps_failing_is_given_up(engine: Engine) -> None:
    add_job(engine)

    def work(_claim: Claim) -> None:
        msg = "no answer"
        raise ConnectionError(msg)

    handler = FakeHandler(work)
    with _working(engine, handler):
        _wait_for(lambda: rows(engine)[0].status == JobStatus.FAILED)

    assert len(handler.started) == 2
    assert [error for _claim, error in handler.given_up] == ["ConnectionError: no answer"]


def test_a_job_that_stops_each_of_its_workers_is_given_up_without_being_run(
    engine: Engine,
) -> None:
    add_job(engine)
    queue = SqlJobQueue(engine)
    for _ in range(2):
        assert queue.claim([KIND], "a worker that stops", timedelta(0)) is not None
    handler = FakeHandler()

    with _working(engine, handler):
        _wait_for(lambda: rows(engine)[0].status == JobStatus.FAILED)

    assert handler.started == []
    assert len(handler.given_up) == 1


def test_a_long_job_keeps_its_lease(engine: Engine) -> None:
    add_job(engine)
    lease = timedelta(milliseconds=600)
    handler = FakeHandler(lambda _claim: time.sleep(lease.total_seconds() * 2.5))

    with _working(engine, handler, _limits(lease=lease)):
        _wait_for(lambda: not rows(engine))

    assert [claim.attempt for claim in handler.started] == [1]


def test_a_stop_waits_for_the_job_being_done(engine: Engine) -> None:
    add_job(engine)
    handler = FakeHandler(lambda _claim: time.sleep(0.2))

    with _working(engine, handler):
        _wait_for(lambda: bool(handler.started))

    assert rows(engine) == []


def test_a_stop_gives_back_a_job_that_takes_too_long(engine: Engine) -> None:
    add_job(engine)
    finish = threading.Event()

    def work(_claim: Claim) -> None:
        finish.wait(PATIENCE)

    handler = FakeHandler(work)

    with _working(engine, handler, _limits(stop=SOON)):
        _wait_for(lambda: bool(handler.started))

    [row] = rows(engine)
    assert (row.status, row.failures) == (JobStatus.QUEUED, 0)
    finish.set()


def test_long_jobs_leave_room_for_the_other_kind(engine: Engine) -> None:
    short = JobKind("short")
    release = threading.Event()
    for _ in range(3):
        add_job(engine)
    add_job(engine, short)
    long_jobs, short_jobs = FakeHandler(lambda _claim: _hold(release)), FakeHandler()
    limits = replace(_limits(), concurrency={KIND: 1, short: 1})
    worker = Worker(SqlJobQueue(engine), {KIND: long_jobs, short: short_jobs}, limits)
    thread = threading.Thread(target=worker.run, daemon=True)
    thread.start()
    try:
        _wait_for(lambda: len(short_jobs.started) == 1)
        assert len(long_jobs.started) == 1, "the long jobs ahead of it did not keep it waiting"
    finally:
        release.set()
        worker.stop()
        thread.join(PATIENCE)


def _hold(release: threading.Event) -> None:
    release.wait(PATIENCE)


def test_a_job_that_gets_no_thread_goes_back_to_the_queue(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_job(engine)
    handler = FakeHandler()
    start, refused = threading.Thread.start, 0

    def starting(thread: threading.Thread) -> None:
        nonlocal refused
        if thread.name == "job" and refused == 0:
            refused += 1
            raise RuntimeError("can't start new thread")  # noqa: EM101, TRY003 - the words of Python
        start(thread)

    monkeypatch.setattr(threading.Thread, "start", starting)

    with _working(engine, handler):
        _wait_for(lambda: not rows(engine))

    assert refused == 1
    assert [claim.failures for claim in handler.started] == [0]


class _QueueNotingThread(SqlJobQueue):
    """Notes the thread that records a job done."""

    completed_on: threading.Thread | None = None

    def complete(self, claim: Claim) -> bool:
        self.completed_on = threading.current_thread()
        return super().complete(claim)


async def test_a_job_that_a_task_holds_is_recorded_done_off_the_thread_of_the_loop(
    engine: Engine,
) -> None:
    queue = _QueueNotingThread(engine)
    worker = Worker(queue, {KIND: FakeHandler()}, _limits())
    with make_sync_session_factory(engine).begin() as session:
        claim = worker.enqueue_owned(session, KIND, {})

    async with worker.holding(claim):
        assert len(rows(engine)) == 1
    worker.close()

    assert queue.completed_on not in (None, threading.current_thread())
    assert not rows(engine), "the job leaves the queue once it is done"
