"""The queue of the jobs, kept in the database of the application.

A worker owns a job for a limited time, its lease, and renews the lease while it works. When the
worker goes silent the lease runs out and another worker claims the job. The first one may only
have been paused and go on later, so what it writes is checked: `Claim.guard` refuses the commit of
a session whose claim is no longer the last one.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Protocol

from sqlalchemy import and_, case, delete, event, func, or_, select, update

from khoailanggraph.shared.database.db import SQLITE, make_sync_session_factory
from khoailanggraph.shared.database.json_bytes import json_bytes, read_object
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.jobs.models import JobKind, JobRow, JobStatus
from khoailanggraph.shared.time.system_clock import utcnow

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping
    from uuid import UUID

    from sqlalchemy import ColumnElement, Engine
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session


# The attempt of a job that its first owner claims as it writes it.
FIRST_ATTEMPT = 1


class LeaseLostError(Exception):
    """The job was given to another worker, or back to the queue, while this one worked on it."""


@dataclass(frozen=True)
class Claim:
    """A job that a worker owns for now."""

    job_id: UUID
    kind: JobKind
    payload: Mapping[str, object]
    attempt: int
    # The earlier attempts that ended without a result.
    failures: int

    def guard(self, session: Session) -> None:
        """Let this session commit only while the claim holds; after that a commit raises
        `LeaseLostError` and writes nothing."""

        def _check(committing: Session) -> None:
            # The row stays locked until the commit ends, so no other worker claims the job between
            # the check and the commit.
            held = committing.scalar(
                select(JobRow.id).where(_is_held(self)).with_for_update(read=True)
            )
            if held is None:
                msg = f"the claim of job {self.job_id} ended (attempt {self.attempt})"
                raise LeaseLostError(msg)

        event.listen(session, "before_commit", _check)


class JobQueue(Protocol):
    """What a worker needs of a queue. A change through a claim that ended answers False and does
    nothing."""

    def claim(self, kinds: Collection[JobKind], owner: str, lease: timedelta) -> Claim | None:
        """Take the job of these kinds that has waited longest, or None."""
        ...

    def renew(self, claim: Claim, lease: timedelta) -> bool:
        """Own the job for another lease from now."""
        ...

    def complete(self, claim: Claim) -> bool:
        """The job is done."""
        ...

    def release(self, claim: Claim) -> bool:
        """Give the job back at once; it does not count as a failure."""
        ...

    def retry(self, claim: Claim, error: str, delay: timedelta) -> bool:
        """The attempt failed: let a worker claim the job again after the delay."""
        ...

    def give_up(self, claim: Claim, error: str) -> bool:
        """Keep the job as failed; no worker claims it again."""
        ...


def enqueue(session: Session | AsyncSession, kind: JobKind, payload: Mapping[str, object]) -> UUID:
    """Write a job in the transaction of the session: it exists once that commits, with the rows it
    is about, or not at all."""
    row = JobRow(
        id=new_id(),
        kind=kind,
        payload_json=json_bytes(dict(payload)),
        # The time that `claim` compares with: by the clock of this process, the job could be due
        # only in a moment, or an hour, of the database.
        available_at=utcnow() if _is_sqlite(session) else func.clock_timestamp(),
    )
    session.add(row)
    return row.id


def enqueue_claimed(
    session: Session | AsyncSession,
    kind: JobKind,
    payload: Mapping[str, object],
    owner: str,
    lease: timedelta,
) -> Claim:
    """Write a job that `owner` claims at once, in the transaction of the session, for the process
    that does the job itself: no other worker takes it while the owner renews its lease, and any
    worker takes it once the lease runs out."""
    job_id = new_id()
    now = utcnow() if _is_sqlite(session) else func.clock_timestamp()
    session.add(
        JobRow(
            id=job_id,
            kind=kind,
            payload_json=json_bytes(dict(payload)),
            status=JobStatus.RUNNING,
            attempt=FIRST_ATTEMPT,
            lease_owner=owner,
            lease_expires_at=now + lease,
            available_at=now,
        )
    )
    return Claim(job_id, kind, dict(payload), FIRST_ATTEMPT, failures=0)


def payloads_of(session: Session, kind: JobKind) -> list[Mapping[str, object]]:
    """The payloads of the jobs of a kind that wait, are being done or were given up."""
    rows = session.scalars(select(JobRow.payload_json).where(JobRow.kind == kind))
    return [read_object(payload) for payload in rows]


def _is_held(claim: Claim) -> ColumnElement[bool]:
    return and_(
        JobRow.id == claim.job_id,
        JobRow.attempt == claim.attempt,
        JobRow.status == JobStatus.RUNNING,
    )


def _is_sqlite(session: Session | AsyncSession) -> bool:
    return session.get_bind().dialect.name == SQLITE


def _now(session: Session) -> datetime:
    """The time of the database, since the clocks of the workers may differ. A SQLite database is a
    file of one machine, which has one clock."""
    if _is_sqlite(session):
        return utcnow().replace(tzinfo=None)
    moment: datetime = session.execute(select(func.clock_timestamp())).scalar_one()
    return moment.astimezone(UTC).replace(tzinfo=None)


class SqlJobQueue(JobQueue):
    """`JobQueue` on the table `jobs`, the same on SQLite and PostgreSQL."""

    def __init__(self, engine: Engine) -> None:
        self._sessions = make_sync_session_factory(engine)

    def claim(self, kinds: Collection[JobKind], owner: str, lease: timedelta) -> Claim | None:  # noqa: D102 - see JobQueue
        with self._sessions.begin() as session:
            now = _now(session)
            expired = and_(JobRow.status == JobStatus.RUNNING, JobRow.lease_expires_at <= now)
            waiting = and_(JobRow.status == JobStatus.QUEUED, JobRow.available_at <= now)
            next_job = (
                select(JobRow.id)
                .where(JobRow.kind.in_(kinds), or_(waiting, expired))
                .order_by(JobRow.available_at, JobRow.created_at)
                .limit(1)
                # Another worker that claims now takes the next job instead of waiting. SQLite
                # leaves this out: it has one writer at a time.
                .with_for_update(skip_locked=True)
                .scalar_subquery()
            )
            row = session.execute(
                update(JobRow)
                .where(JobRow.id == next_job)
                .values(
                    status=JobStatus.RUNNING,
                    attempt=JobRow.attempt + 1,
                    failures=JobRow.failures
                    + case((JobRow.status == JobStatus.RUNNING, 1), else_=0),
                    lease_owner=owner,
                    lease_expires_at=now + lease,
                )
                .returning(
                    JobRow.id, JobRow.kind, JobRow.payload_json, JobRow.attempt, JobRow.failures
                )
                .execution_options(synchronize_session=False)
            ).one_or_none()
        if row is None:
            return None
        return Claim(row.id, row.kind, read_object(row.payload_json), row.attempt, row.failures)

    def renew(self, claim: Claim, lease: timedelta) -> bool:  # noqa: D102 - see JobQueue
        with self._sessions.begin() as session:
            return self._change(session, claim, lease_expires_at=_now(session) + lease)

    def complete(self, claim: Claim) -> bool:  # noqa: D102 - see JobQueue
        with self._sessions.begin() as session:
            done = session.execute(delete(JobRow).where(_is_held(claim)).returning(JobRow.id))
            return done.one_or_none() is not None

    def release(self, claim: Claim) -> bool:  # noqa: D102 - see JobQueue
        with self._sessions.begin() as session:
            return self._change(session, claim, status=JobStatus.QUEUED, lease_owner=None)

    def retry(self, claim: Claim, error: str, delay: timedelta) -> bool:  # noqa: D102 - see JobQueue
        with self._sessions.begin() as session:
            return self._change(
                session,
                claim,
                status=JobStatus.QUEUED,
                failures=JobRow.failures + 1,
                last_error=error,
                lease_owner=None,
                available_at=_now(session) + delay,
            )

    def give_up(self, claim: Claim, error: str) -> bool:  # noqa: D102 - see JobQueue
        with self._sessions.begin() as session:
            return self._change(
                session, claim, status=JobStatus.FAILED, last_error=error, lease_owner=None
            )

    @staticmethod
    def _change(session: Session, claim: Claim, **values: object) -> bool:
        changed = session.execute(
            update(JobRow)
            .where(_is_held(claim))
            .values(**values)
            .returning(JobRow.id)
            .execution_options(synchronize_session=False)
        )
        return changed.one_or_none() is not None
