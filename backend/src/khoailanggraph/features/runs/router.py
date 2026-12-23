"""The routes of the messages of a thread and of its runs."""

from __future__ import annotations

import asyncio
import json as jsonlib
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from khoailanggraph.domain.statuses import FINISHED_RUN_STATUSES, InterruptStatus
from khoailanggraph.features.runs import config as run_config
from khoailanggraph.features.runs import (
    events,
    message_router,
    messages,
    review_router,
    schemas,
    service,
)
from khoailanggraph.features.runs.dependencies import (
    DefaultMonthlyBudget,
    OwnedRun,
    OwnsRun,
    Policy,
    RunRequestLimit,
    run_dispatcher,
)
from khoailanggraph.features.runs.locking import lock_owned_run
from khoailanggraph.features.runs.models import (
    DirectiveRow,
    InterruptRow,
    RunEventRow,
    RunRow,
    RunStepRow,
)
from khoailanggraph.features.runs.monthly_usage import usage_of_month
from khoailanggraph.features.runs.usage_schemas import UsageResponse  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.features.threads import OwnsThread
from khoailanggraph.features.threads import service as thread_service
from khoailanggraph.features.threads.models import ThreadRow
from khoailanggraph.modules.projects import projects_facade
from khoailanggraph.platform.clock import utcnow
from khoailanggraph.platform.http import deps
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.platform.http.idempotency import Idempotent  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.pages import MAX_LIMIT, Cursor, Page
from khoailanggraph.platform.ids import UUID, new_id
from khoailanggraph.platform.json_bytes import json_bytes, read_object
from khoailanggraph.platform.paging import fetch_page
from khoailanggraph.shared.types.errors import (
    ErrorCode,
    field_invalid,
    invalid_state,
    not_found,
    run_already_active,
)
from khoailanggraph.shared.types.media_types import MediaType
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


router = APIRouter(tags=["runs"])
router.include_router(message_router.router)
router.include_router(review_router.router)


@router.get("/threads/{thread_id}/runs", dependencies=[OwnsThread])
async def list_runs(
    thread_id: UUID,
    db: deps.DbSession,
    cursor: Cursor = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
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
    return Page(items=[service.runs_output(row) for row in rows], next_cursor=next_cursor)


@router.get("/runs/{run_id}")
async def get_run(  # noqa: D103 - older than the rule
    row: OwnedRun,
) -> schemas.Run:
    return service.runs_output(row)


@router.get("/runs/{run_id}/steps", dependencies=[OwnsRun])
async def get_run_steps(
    run_id: UUID,
    db: deps.DbSession,
    cursor: Cursor = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
) -> Page[schemas.RunStep]:
    """Run steps in order, with usage and produced ItemRefs."""
    statement = select(RunStepRow).where(RunStepRow.run_id == run_id).order_by(RunStepRow.sequence)
    rows, next_cursor = await fetch_page(db, statement, cursor=cursor, limit=limit)
    return Page(items=[service.run_step_output(row) for row in rows], next_cursor=next_cursor)


@router.get("/runs/{run_id}/stream", dependencies=[OwnsRun])
async def stream_run_events(
    run_id: UUID,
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
                if row.type == "done":  # noqa: PLR2004 - older than the rule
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
    run_id: UUID,
    db: deps.DbSession,
    cursor: Cursor = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
) -> Page[schemas.Directive]:
    """The directives of a run with their items, ordered by iteration: why the run looped."""
    statement = (
        select(DirectiveRow)
        .where(DirectiveRow.run_id == run_id)
        .order_by(DirectiveRow.iteration, DirectiveRow.created_at, DirectiveRow.id)
    )
    rows, next_cursor = await fetch_page(db, statement, cursor=cursor, limit=limit)
    views = [await service.directive_output(db, row) for row in rows]
    return Page(items=views, next_cursor=next_cursor)


@router.get("/runs/{run_id}/state")
async def get_run_state(
    run_id: UUID,
    run: OwnedRun,
    db: deps.DbSession,
) -> schemas.RunState:
    """The workflow state after the latest step that saved one."""
    step = await db.scalar(
        select(RunStepRow)
        .where(RunStepRow.run_id == run_id, RunStepRow.state_json.is_not(None))
        .order_by(RunStepRow.sequence.desc())
        .limit(1)
    )
    return service.run_state_output(run, step)


@router.get("/runs/{run_id}/steps/{step_id}/state")
async def get_step_state(
    run_id: UUID,
    run: OwnedRun,
    step_id: UUID,
    db: deps.DbSession,
) -> schemas.RunState:
    """The workflow state saved after one step: the starting point of a retry from the next."""
    step = await db.get(RunStepRow, step_id)
    if step is None or step.run_id != run_id or step.state_json is None:
        raise not_found(messages.STEP_STATE_MISSING)
    return service.run_state_output(run, step)


class RetryBody(BaseModel):
    """POST /runs/{id}/retry: the step the new run starts from."""

    model_config = ConfigDict(extra="forbid")

    from_step_id: UUID


@router.post(
    "/runs/{run_id}/retry",
    status_code=202,
    response_model=schemas.Run,
    dependencies=[RunRequestLimit],
)
@raises(ErrorCode.RUN_ALREADY_ACTIVE, ErrorCode.BUDGET_EXCEEDED, ErrorCode.INVALID_STATE)
async def retry_run(
    run_id: UUID,
    run: OwnedRun,
    policy: Policy,
    db: deps.DbSession,
    idempotent: Idempotent,
    request: Request,
    body: RetryBody,
) -> Any:  # noqa: ANN401 - older than the rule
    """Create a new run that starts from a step of this run. The new run resolves its
    settings now, with what the sender chose for the run it retries; earlier steps are not executed
    again."""
    user_id = policy.user_id
    replayed = await idempotent.replay()
    if replayed is not None:
        return replayed
    if await service.project_has_active_run(db, run.project_id):
        raise run_already_active(messages.RUN_ALREADY_ACTIVE)
    step = await db.get(RunStepRow, body.from_step_id)
    if step is None or step.run_id != run_id:
        raise field_invalid(field="from_step_id", message=messages.NOT_A_STEP)
    await policy.ensure_budget()
    await thread_service.get_thread_row(db, run.thread_id, user_id)
    project = await projects_facade(db).open_project(run.project_id, user_id)
    choices = run_config.choices_of(run.input_json)
    resolved = await policy.resolve_config(project, choices)
    run_input = {
        "retry_from_step_id": str(step.id),
        **run_config.choices_input(choices),
    }
    try:
        retry = await service.create_run(
            db,
            run.thread_id,
            lambda number: RunRow(
                id=new_id(),
                thread_id=run.thread_id,
                project_id=run.project_id,
                number=number,
                started_by=user_id,
                workflow_name=run.workflow_name,
                workflow_version=run.workflow_version,
                status=RunStatus.QUEUED,
                current_stage=step.stage,
                run_config_json=json_bytes(resolved),
                usage_json=json_bytes(service.ZERO_USAGE),
                retry_of_run_id=run.id,
                input_json=json_bytes(run_input),
            ),
        )
    except service.RunConflictError:
        # Another request started a run of the thread between the check above and the write.
        raise run_already_active(messages.RUN_ALREADY_ACTIVE) from None
    await run_dispatcher(request.app).commit_and_start(db, retry.id)
    await db.refresh(retry)
    result = service.runs_output(retry).model_dump(mode="json")
    return await idempotent.remember(202, result)


@router.post("/runs/{run_id}/cancel", status_code=202, dependencies=[OwnsRun])
@raises(ErrorCode.INVALID_STATE)
async def cancel_run(
    run_id: UUID,
    user: CurrentUser,
    db: deps.DbSession,
) -> schemas.Run:
    """Stop an unfinished run: the run becomes cancelled, a pending interrupt is cancelled
    with it and the stream sends `done`. A walk in progress stops at the end of its step; items
    already written stay. A finished run responds 409. Takes the lock of the thread first."""
    row = await lock_owned_run(db, run_id)
    thread = await db.get_one(ThreadRow, row.thread_id)
    if row.status in FINISHED_RUN_STATUSES:
        msg = messages.RUN_ALREADY_FINISHED.format(status=row.status)
        raise invalid_state(msg)
    row.status = RunStatus.CANCELLED
    row.finished_at = utcnow()
    for pending in (
        await db.scalars(
            select(InterruptRow).where(
                InterruptRow.run_id == run_id,
                InterruptRow.status == InterruptStatus.PENDING,
            )
        )
    ).all():
        pending.status = InterruptStatus.CANCELLED
    thread.current_stage = row.current_stage
    await service.undeliver_pending(db, row.thread_id)
    await db.commit()
    done = {"status": RunStatus.CANCELLED}
    last = await events.append_event_beside_walk(db, run_id, "done", done)
    row = await service.get_run_row(db, run_id, UUID(str(user.id)))
    row.last_event_id = last
    await db.flush()
    return service.runs_output(row)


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
