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

from khoailanggraph.modules.runs.application.run_cancellation import RunCancellation  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.modules.runs.application.run_retry import RunRetry  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.modules.runs.infrastructure.api import outputs, review_router, schemas
from khoailanggraph.modules.runs.infrastructure.api.dependencies import (
    OwnedRun,
    OwnedRunRow,
    OwnsRun,
    RunRequestLimit,
    kept_states_of,
    run_cancellation,
    run_dispatcher_of,
    run_retry,
)
from khoailanggraph.modules.runs.infrastructure.read_models.run_record_reads import (
    directive_rows_of_run,
    event_rows_after,
    latest_step_row_with_state,
    refreshed_run_row,
    run_rows_of_thread,
    step_row,
    step_rows_of_run,
)
from khoailanggraph.modules.runs.infrastructure.read_models.run_usage import (
    usage_of_run,
    usage_of_runs,
    usage_of_steps,
)
from khoailanggraph.modules.runs.infrastructure.repositories.repositories import run_of_row
from khoailanggraph.modules.threads.adapters import OwnsThread
from khoailanggraph.modules.usage import UsageTotals
from khoailanggraph.shared.database.json_bytes import read_object
from khoailanggraph.shared.http import deps
from khoailanggraph.shared.http.idempotent_requests.idempotency import Idempotent  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.responses.pages import DEFAULT_LIMIT, Cursor, Page, PageLimit
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.ids.random_ids import UUID
from khoailanggraph.shared.kernel.aggregate_ids import RunId, ThreadId
from khoailanggraph.shared.kernel.run_event_type import RunEventType
from khoailanggraph.shared.types.errors import (
    ErrorCode,
    not_found,
)
from khoailanggraph.shared.types.media_types import MediaType

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Mapping

    from khoailanggraph.modules.runs.infrastructure.tables import RunRow, RunStepRow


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
    rows, next_cursor = await run_rows_of_thread(
        db, thread_id, workflow_name=workflow, cursor=cursor, limit=limit
    )
    usages = await usage_of_runs(db, [row.id for row in rows])
    return Page.by_position(
        items=[outputs.run_output(run_of_row(row), usages[row.id]) for row in rows],
        next_position=next_cursor,
    )


@router.get("/runs/{run_id}")
async def get_run(  # noqa: D103 - older than the rule
    row: OwnedRunRow,
    db: deps.DbSession,
) -> schemas.Run:
    return outputs.run_output(run_of_row(row), await usage_of_run(db, row.id))


@router.get("/runs/{run_id}/steps", dependencies=[OwnsRun])
async def get_run_steps(
    run_id: RunId,
    db: deps.DbSession,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[schemas.RunStep]:
    """Run steps in order, with usage and produced ItemRefs."""
    rows, next_cursor = await step_rows_of_run(db, run_id, cursor=cursor, limit=limit)
    usages = await usage_of_steps(db, [row.id for row in rows])
    return Page.by_position(
        items=[outputs.run_step_output(row, usages.get(row.id, UsageTotals())) for row in rows],
        next_position=next_cursor,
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
                rows = await event_rows_after(session, run_id, cursor)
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
    rows, next_cursor = await directive_rows_of_run(db, run_id, cursor=cursor, limit=limit)
    views = [await outputs.directive_output(db, row) for row in rows]
    return Page.by_position(items=views, next_position=next_cursor)


@router.get("/runs/{run_id}/state")
async def get_run_state(
    run_id: RunId,
    run: OwnedRunRow,
    db: deps.DbSession,
    request: Request,
) -> schemas.RunState:
    """The workflow state after the latest step whose state the walk kept."""
    step = await latest_step_row_with_state(db, run_id)
    values = None if step is None else await _kept_values(request, run, step)
    return outputs.run_state_output(run, step if values is not None else None, values or {})


@router.get("/runs/{run_id}/steps/{step_id}/state")
async def get_step_state(
    run_id: RunId,
    run: OwnedRunRow,
    step_id: UUID,
    db: deps.DbSession,
    request: Request,
) -> schemas.RunState:
    """The workflow state that the walk kept after one step: the starting point of a retry from
    the next."""
    step = await step_row(db, step_id)
    values = None
    if step is not None and step.run_id == run_id:
        values = await _kept_values(request, run, step)
    if step is None or values is None:
        raise not_found(messages.STEP_STATE_MISSING)
    return outputs.run_state_output(run, step, values)


async def _kept_values(
    request: Request, run: RunRow, step: RunStepRow
) -> Mapping[str, object] | None:
    """The state that the walk of the run kept after the step; None when it kept none."""
    if step.checkpoint_id is None:
        return None
    return await asyncio.to_thread(
        kept_states_of(request.app).kept_state,
        run.workflow_name,
        run.workflow_version,
        RunId(run.id),
        step.checkpoint_id,
    )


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
    await run_dispatcher_of(request.app).commit_and_start(db, retry.id)
    row = await refreshed_run_row(db, retry.id)
    usage = await usage_of_run(db, row.id)
    result = outputs.run_output(run_of_row(row), usage).model_dump(mode="json")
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
    run = await cancellation.cancel(run_id)
    return outputs.run_output(run, await usage_of_run(db, run_id))
