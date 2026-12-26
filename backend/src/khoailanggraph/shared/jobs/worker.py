"""The loop that claims jobs and does them, some at a time, each on a thread of its own."""

from __future__ import annotations

import os
import socket
import threading
import time
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

import structlog

from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.jobs.queue import LeaseLostError

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import timedelta
    from uuid import UUID

    from khoailanggraph.shared.jobs.models import JobKind
    from khoailanggraph.shared.jobs.queue import Claim, JobQueue

logger = structlog.get_logger(__name__)

# A lease is renewed this many times before it would run out, so one failed renewal loses nothing.
RENEWALS_PER_LEASE = 3


class JobHandler(Protocol):
    """Does the jobs of one kind."""

    def run(self, claim: Claim) -> None:
        """Do the job. It may have been started before: `claim.attempt` is above 1 then, and what
        that attempt committed is still there. Guard each session with `claim.guard`."""
        ...

    def gave_up(self, claim: Claim, error: str) -> None:
        """The job failed too often and is not tried again: record that where its result is
        awaited."""
        ...


@dataclass(frozen=True)
class WorkerLimits:
    """How much a worker does at once, and how long it waits."""

    # The jobs of each kind at the same time: long ones leave room for the short ones that way.
    concurrency: Mapping[JobKind, int]
    # How long a worker may stay silent before its jobs go to another one.
    lease: timedelta
    # The wait before it looks again when no job was there.
    poll_interval: timedelta
    # The attempts without a result after which a job is given up.
    max_failures: int
    # The wait before a failed job is tried again; it doubles with each failure.
    retry_delay: timedelta
    # How long a planned stop waits for the jobs that are being done.
    shutdown_timeout: timedelta


class Worker:
    """Claims the jobs of the kinds it has a handler for, until it is told to stop."""

    def __init__(
        self,
        queue: JobQueue,
        handlers: Mapping[JobKind, JobHandler],
        limits: WorkerLimits,
    ) -> None:
        self._queue = queue
        self._handlers = dict(handlers)
        self._limits = limits
        self.name = f"{socket.gethostname()}:{os.getpid()}:{new_id().hex[:8]}"
        self._stopping = threading.Event()
        self._ended = threading.Event()
        # Set when there may be something to do before the next look: a job ended, or a stop.
        self._wake = threading.Event()
        self._lock = threading.Lock()
        # By job and attempt: a lost job may come back to this worker while its first thread runs.
        self._active: dict[tuple[UUID, int], tuple[Claim, threading.Thread]] = {}

    def stop(self) -> None:
        """Claim no more jobs and let `run` return; safe to call from a signal handler."""
        self._stopping.set()
        self._wake.set()

    def run(self) -> None:
        """Work until `stop`; then wait for the jobs being done and give the others back."""
        logger.info("worker started", worker=self.name, kinds=sorted(self._handlers))
        renewal = threading.Thread(target=self._renew_leases, daemon=True, name="job-leases")
        renewal.start()
        try:
            while not self._stopping.is_set():
                self._wake.clear()
                if self._stopping.is_set():
                    break
                if not self._start_next():
                    self._wake.wait(self._limits.poll_interval.total_seconds())
        finally:
            self._finish_active()
            self._ended.set()
            renewal.join()
            logger.info("worker stopped", worker=self.name)

    def _start_next(self) -> bool:
        """Claim a job and start it; False when there is none or no room for one."""
        with self._lock:
            working = Counter(claim.kind for claim, _thread in self._active.values())
        open_kinds = [
            kind for kind, limit in self._limits.concurrency.items() if working[kind] < limit
        ]
        if not open_kinds:
            return False
        try:
            claim = self._queue.claim(open_kinds, self.name, self._limits.lease)
        except Exception:
            logger.exception("no job could be claimed")
            return False
        if claim is None:
            return False
        thread = threading.Thread(target=self._run_job, args=(claim,), daemon=True, name="job")
        with self._lock:
            self._active[claim.job_id, claim.attempt] = (claim, thread)
        try:
            thread.start()
        except RuntimeError:
            # The machine has no room for a thread: another worker may have.
            logger.exception("job not started", job_id=str(claim.job_id))
            with self._lock:
                self._active.pop((claim.job_id, claim.attempt), None)
            self._give_back(claim)
            return False
        return True

    def _run_job(self, claim: Claim) -> None:
        with structlog.contextvars.bound_contextvars(
            job_id=str(claim.job_id), job_kind=claim.kind, job_attempt=claim.attempt
        ):
            try:
                self._try_job(claim)
            except LeaseLostError:
                logger.warning("job taken over while this worker was on it")
            except Exception:
                # The queue did not answer: the lease runs out and the job is claimed again.
                logger.exception("the end of the job was not recorded")
            finally:
                with self._lock:
                    self._active.pop((claim.job_id, claim.attempt), None)
                self._wake.set()

    def _try_job(self, claim: Claim) -> None:
        if claim.failures >= self._limits.max_failures:
            self._give_up(claim, "the workers that had the job stopped without a result")
            return
        try:
            self._handlers[claim.kind].run(claim)
        except LeaseLostError:
            raise
        except Exception as exc:
            logger.exception("job failed")
            error = f"{type(exc).__name__}: {exc}"
            if claim.failures + 1 >= self._limits.max_failures:
                self._give_up(claim, error)
            else:
                self._queue.retry(claim, error, self._limits.retry_delay * 2**claim.failures)
            return
        if not self._queue.complete(claim):
            logger.warning("job done after another worker took it over")

    def _give_up(self, claim: Claim, error: str) -> None:
        logger.error("job given up", failures=claim.failures, error=error)
        try:
            self._handlers[claim.kind].gave_up(claim, error)
        except LeaseLostError:
            raise
        except Exception:
            logger.exception("the handler did not record that its job was given up")
        self._queue.give_up(claim, error)

    def _renew_leases(self) -> None:
        pause = self._limits.lease.total_seconds() / RENEWALS_PER_LEASE
        while not self._ended.wait(pause):
            with self._lock:
                claims = [claim for claim, _thread in self._active.values()]
            for claim in claims:
                try:
                    self._queue.renew(claim, self._limits.lease)
                except Exception:
                    logger.exception("lease not renewed", job_id=str(claim.job_id))

    def _finish_active(self) -> None:
        deadline = time.monotonic() + self._limits.shutdown_timeout.total_seconds()
        with self._lock:
            active = list(self._active.values())
        for claim, thread in active:
            thread.join(max(deadline - time.monotonic(), 0))
            if thread.is_alive():
                logger.warning("job given back at the stop", job_id=str(claim.job_id))
                self._give_back(claim)

    def _give_back(self, claim: Claim) -> None:
        try:
            self._queue.release(claim)
        except Exception:
            logger.exception("job not given back", job_id=str(claim.job_id))
