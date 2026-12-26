"""The routes of the messages of a thread and of its runs."""

from __future__ import annotations

import asyncio
import json as jsonlib
from http import HTTPStatus
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import (
    JSONResponse,
    StreamingResponse,
)
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from khoailanggraph.modules.runs.application.run_cancellation import RunCancellation  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.modules.runs.application.run_retry import RunRetry  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.modules.runs.infrastructure import events, outputs, review_router, schemas
from khoailanggraph.modules.runs.infrastructure.dependencies import (
    DefaultMonthlyBudget,
    OwnedRun,
    OwnedRunRow,
    OwnsRun,
    RunRequestLimit,
    run_cancellation,
    run_retry,
    run_starts,
)
from khoailanggraph.modules.runs.infrastructure.monthly_usage import usage_of_month
from khoailanggraph.modules.runs.infrastructure.repositories import run_of_row
from khoailanggraph.modules.runs.infrastructure.tables import (
    DirectiveRow,
    RunEventRow,
    RunRow,
    RunStepRow,
)
from khoailanggraph.modules.runs.infrastructure.usage_schemas import UsageResponse  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.modules.threads import OwnsThread
from khoailanggraph.shared.database.json_bytes import read_object
from khoailanggraph.shared.database.paging import fetch_page
from khoailanggraph.shared.http import deps
from khoailanggraph.shared.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.guard_errors import raises
from khoailanggraph.shared.http.idempotency import Idempotent  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.pages import DEFAULT_LIMIT, Cursor, Page, PageLimit
from khoailanggraph.shared.random_ids import UUID
from khoailanggraph.shared.types.aggregate_ids import RunId, ThreadId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.types.errors import (
    ErrorCode,
    not_found,
)
from khoailanggraph.shared.types.media_types import MediaType
from khoailanggraph.shared.types.run_event_type import RunEventType
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


router = APIRouter(tags=["runs"])
router.include_router(review_router.router)


@router.get("/threads/{thread_id}/runs", dependencies=[OwnsThread])
async def list_runs(
    thread_id: ThreadId,
    db: deps.DbSession,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
    workflow: Annotated[str | None, Query()] = None,
) -> Page[schemas.Run]:
    """The runs of one thread, newest first: every run, or only those of the workflow that
    `?workflow=` names."""
    statement = (
        select(RunRow)
        .where(RunRow.thread_id == thread_id)
        .order_by(RunRow.created_at.desc(), RunRow.id)
    )
    if workflow is not None:
        statement = statement.where(RunRow.workflow_name == workflow)
    rows, next_cursor = await fetch_page(db, statement, cursor=cursor, limit=limit)
    return Page.by_position(
        items=[outputs.run_output(run_of_row(row)) for row in rows], next_position=next_cursor
    )


@router.get("/runs/{run_id}")
async def get_run(  # noqa: D103 - older than the rule
    row: OwnedRunRow,
) -> schemas.Run:
    return outputs.run_output(run_of_row(row))


@router.get("/runs/{run_id}/steps", dependencies=[OwnsRun])
async def get_run_steps(
    run_id: RunId,
    db: deps.DbSession,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[schemas.RunStep]:
    """Run steps in order, with usage and produced ItemRefs."""
    statement = select(RunStepRow).where(RunStepRow.run_id == run_id).order_by(RunStepRow.sequence)
    rows, next_cursor = await fetch_page(db, statement, cursor=cursor, limit=limit)
    return Page.by_position(
        items=[outputs.run_step_output(row) for row in rows], next_position=next_cursor
    )


@router.get("/runs/{run_id}/stream", dependencies=[OwnsRun])
async def stream_run_events(
    run_id: RunId,
    request: Request,
    db: deps.DbSession,
    after: Annotated[int | None, Query(ge=0)] = None,
) -> StreamingResponse:
    """SSE: the run event log, live and replayable.

    `id:` = the event sequence, so `Last-Event-ID` (or `?after=`) resumes
    exactly where a dropped connection left; a comment `: ping` keeps the
    connection warm every 15 s; the stream closes itself after `done` and
    stays open (heartbeats only) while the run waits at an interrupt.
    """
    # The stream reads with sessions of its own. This one goes back to the pool now, so that a
    # stream that is cancelled does not keep a connection checked out.
    await db.close()
    sessions = deps.session_factory(request)
    header_id = request.headers.get("last-event-id") or request.headers.get("Last-Event-ID")
    start = int(header_id) if header_id is not None else after if after is not None else 0

    async def event_source() -> AsyncIterator[bytes]:
        # A first line at once makes a proxy in front of the API send the headers and open the
        # stream, instead of holding it until the first event or ping.
        yield b": open\n\n"
        cursor = start
        idle_seconds = 0.0
        heartbeat_seconds = 15.0
        while True:
            if await request.is_disconnected():
                return
            # A session for each read: the stream outlives the session of the request.
            async with sessions() as session:
                rows = list(
                    (
                        await session.execute(
                            select(RunEventRow)
                            .where(RunEventRow.run_id == run_id, RunEventRow.sequence > cursor)
                            .order_by(RunEventRow.sequence)
                        )
                    ).scalars()
                )
            finished = False
            if rows:
                cursor = rows[-1].sequence
            for row in rows:
                if row.type == RunEventType.DONE:
                    finished = True
                payload = read_object(row.data_json)
                yield (
                    f"id: {row.sequence}\n"
                    f"event: {row.type}\n"
                    f"data: {jsonlib.dumps(payload, ensure_ascii=False)}\n\n"
                ).encode()
            if finished:
                return
            if rows:
                idle_seconds = 0.0
                continue
            idle_seconds += 0.25
            if idle_seconds >= heartbeat_seconds:
                yield b": ping\n\n"
                idle_seconds = 0.0
            await asyncio.sleep(0.25)

    return StreamingResponse(
        event_source(),
        media_type=MediaType.EVENT_STREAM,
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@router.get("/runs/{run_id}/directives", dependencies=[OwnsRun])
async def list_directives(
    run_id: RunId,
    db: deps.DbSession,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[schemas.Directive]:
    """The directives of a run with their items, ordered by iteration: why the run looped."""
    statement = (
        select(DirectiveRow)
        .where(DirectiveRow.run_id == run_id)
        .order_by(DirectiveRow.iteration, DirectiveRow.created_at, DirectiveRow.id)
    )
    rows, next_cursor = await fetch_page(db, statement, cursor=cursor, limit=limit)
    views = [await outputs.directive_output(db, row) for row in rows]
    return Page.by_position(items=views, next_position=next_cursor)


@router.get("/runs/{run_id}/state")
async def get_run_state(
    run_id: RunId,
    run: OwnedRunRow,
    db: deps.DbSession,
) -> schemas.RunState:
    """The workflow state after the latest step that saved one."""
    step = await db.scalar(
        select(RunStepRow)
        .where(RunStepRow.run_id == run_id, RunStepRow.state_json.is_not(None))
        .order_by(RunStepRow.sequence.desc())
        .limit(1)
    )
    return outputs.run_state_output(run, step)


@router.get("/runs/{run_id}/steps/{step_id}/state")
async def get_step_state(
    run_id: RunId,
    run: OwnedRunRow,
    step_id: UUID,
    db: deps.DbSession,
) -> schemas.RunState:
    """The workflow state saved after one step: the starting point of a retry from the next."""
    step = await db.get(RunStepRow, step_id)
    if step is None or step.run_id != run_id or step.state_json is None:
        raise not_found(messages.STEP_STATE_MISSING)
    return outputs.run_state_output(run, step)


class RetryBody(BaseModel):
    """POST /runs/{id}/retry: the step the new run starts from."""

    model_config = ConfigDict(extra="forbid")

    from_step_id: UUID


@router.post(
    "/runs/{run_id}/retry",
    status_code=HTTPStatus.ACCEPTED,
    response_model=schemas.Run,
    dependencies=[RunRequestLimit],
)
@raises(ErrorCode.RUN_ALREADY_ACTIVE, ErrorCode.BUDGET_EXCEEDED, ErrorCode.INVALID_STATE)
async def retry_run(
    run: OwnedRun,
    user: CurrentUser,
    retries: Annotated[RunRetry, Depends(run_retry)],
    db: deps.DbSession,
    idempotent: Idempotent,
    request: Request,
    body: RetryBody,
) -> JSONResponse:
    """Create a new run that starts from a step of this run. The new run resolves its
    settings now, with what the sender chose for the run it retries; earlier steps are not executed
    again."""
    replayed = await idempotent.replay()
    if replayed is not None:
        return replayed
    retry = await retries.retry(run, user.id, body.from_step_id)
    await run_starts(request.app).commit_and_start(db, retry.id)
    row = await db.get_one(RunRow, retry.id)
    await db.refresh(row)
    result = outputs.run_output(run_of_row(row)).model_dump(mode="json")
    return await idempotent.remember(HTTPStatus.ACCEPTED, result)


@router.post("/runs/{run_id}/cancel", status_code=HTTPStatus.ACCEPTED, dependencies=[OwnsRun])
@raises(ErrorCode.INVALID_STATE)
async def cancel_run(
    run_id: RunId,
    cancellation: Annotated[RunCancellation, Depends(run_cancellation)],
    db: deps.DbSession,
) -> schemas.Run:
    """Stop an unfinished run: the run becomes cancelled, a pending interrupt is cancelled
    with it and the stream sends `done`. A walk in progress stops at the end of its step; items
    already written stay. A finished run responds 409. Takes the lock of the thread first."""
    await cancellation.cancel(run_id)
    await db.commit()
    done = {"status": RunStatus.CANCELLED}
    last = await events.append_event_beside_walk(db, run_id, RunEventType.DONE, done)
    row = await db.get_one(RunRow, run_id)
    row.last_event_id = last
    await db.flush()
    return outputs.run_output(run_of_row(row))


# The usage of a user belongs to the account in the schema; it is counted from the runs.
usage_router = APIRouter(tags=["account"])


@usage_router.get("/me/usage")
@raises(ErrorCode.INVALID_REQUEST)
async def get_usage(
    user: CurrentUser,
    db: deps.DbSession,
    default_budget: DefaultMonthlyBudget,
    month: Annotated[str | None, Query()] = None,
    group_by: Annotated[str | None, Query()] = None,
) -> UsageResponse:
    """The tokens and the cost of the user in a calendar month, in total and by group."""
    return await usage_of_month(db, user.id, month, group_by, default_budget)
