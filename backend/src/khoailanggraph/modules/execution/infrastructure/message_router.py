"""The routes of the messages of a thread: a message starts the run that replies to it."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse  # noqa: TC002 - FastAPI reads the annotation at run time
from pydantic import BaseModel, ConfigDict

from khoailanggraph.modules.execution.application.reply_job import ReplyJob
from khoailanggraph.modules.execution.infrastructure import message_schemas, thread_messages
from khoailanggraph.modules.execution.infrastructure.factories import RUN_DISPATCHER
from khoailanggraph.modules.execution.infrastructure.reply_run_recording import reply_run_recording
from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.modules.runs import RunChoices, RunPolicy, UnfinishedRunExistsError
from khoailanggraph.modules.runs.adapters import (
    Policy,
    RunRequestLimit,
    run_output,
    run_store,
    usage_of_run,
)
from khoailanggraph.modules.threads import MessageDelivery
from khoailanggraph.modules.threads.adapters import (
    OwnedThreadSnapshot,
    OwnsThread,
    async_thread_message_store,
)
from khoailanggraph.shared.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.app_state import state_of
from khoailanggraph.shared.http.guard_errors import raises
from khoailanggraph.shared.http.idempotency import Idempotent  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.pages import DEFAULT_LIMIT, Cursor, Page, PageLimit
from khoailanggraph.shared.http.run_defaults import RunDefaultsSchema
from khoailanggraph.shared.types.agent_role import AgentRole
from khoailanggraph.shared.types.aggregate_ids import (
    ThreadId,  # noqa: TC001 - FastAPI reads the annotation at run time
)
from khoailanggraph.shared.types.errors import ErrorCode
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.execution.infrastructure.background import BackgroundRunDispatcher
    from khoailanggraph.modules.runs import Run
    from khoailanggraph.modules.threads import ThreadMessage, ThreadSnapshot
    from khoailanggraph.shared.types.aggregate_ids import (
        UserId,
    )

router = APIRouter(tags=["runs"])


def run_dispatcher(app: FastAPI) -> BackgroundRunDispatcher:
    """What starts the runs and the replies of the app."""
    return state_of(app, RUN_DISPATCHER)


@router.get("/threads/{thread_id}/messages", dependencies=[OwnsThread])
async def list_messages(
    thread_id: ThreadId,
    db: deps.DbSession,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[message_schemas.Message]:
    """The chat messages of a thread in the order they were sent: what the user wrote and the
    report of each step of the agents, with the artifacts and the items it refers to."""
    messages, next_cursor = await async_thread_message_store(db).reads.page_of_thread(
        thread_id, cursor=cursor, limit=limit
    )
    return Page.by_position(
        items=[thread_messages.message_output(message) for message in messages],
        next_position=next_cursor,
    )


class MessageBody(BaseModel):
    """POST /threads/{id}/messages: the text, and the settings a run started by it uses."""

    model_config = ConfigDict(extra="forbid")

    content: str
    run_config: RunDefaultsSchema | None = None
    models: dict[AgentRole, ModelId] | None = None


async def _sent(
    db: AsyncSession, message: ThreadMessage, run: Run
) -> message_schemas.SendMessageResponse:
    """The response for a message: the message, and the run that took it."""
    return message_schemas.SendMessageResponse(
        message=thread_messages.message_output(message),
        run=run_output(run, await usage_of_run(db, run.id)),
    )


async def _wait_for_run(
    db: AsyncSession, message: ThreadMessage, run: Run
) -> message_schemas.SendMessageResponse:
    """The response for a message that waits in the run of its thread that is unfinished."""
    store = async_thread_message_store(db)
    await store.deliveries.mark_pending([message.id], run.id)
    waiting = await store.reads.message(message.id)
    return await _sent(db, waiting or message, run)


async def _start_reply_or_wait(
    db: AsyncSession, user_id: UserId, thread: ThreadSnapshot, message: ThreadMessage
) -> Run | message_schemas.SendMessageResponse:
    """The run of the assistant that replies to the message, or the response of a message that
    waits.

    The assistant replies to one message of a thread at a time. A message that comes while it
    replies to another waits for that run, and the job of that run replies to it when it ends. This
    request holds the lock of the thread since it numbered the message, and a run of the assistant
    ends under its own lock: it ends after the wait is committed, and sees the message.
    """
    try:
        return await reply_run_recording(db).start(user_id, thread, message)
    except UnfinishedRunExistsError as conflict:
        return await _wait_for_run(db, message, conflict.existing)


async def _send(
    dispatcher: BackgroundRunDispatcher,
    db: AsyncSession,
    policy: RunPolicy,
    thread: ThreadSnapshot,
    body: MessageBody,
) -> message_schemas.SendMessageResponse:
    """Store a message of the user and hand it to what replies to it.

    The assistant decides first whether the message belongs to the workflow or to the application.
    A message about the application is replied to and stored, with no run; every other message
    starts a run, or waits as pending in the run that is unfinished, exactly as before.
    """
    run_config = body.run_config
    choices = RunChoices(
        run_defaults=None if run_config is None else run_config.to_run_defaults(),
        models=body.models,
    )
    await policy.check_message(body.content, choices)
    user_id = policy.user_id
    # The thread may name any id; only the project of the caller is read, and a thread of another
    # user responds as missing.
    await projects_facade(db).open_project(thread.project_id, user_id)

    # The message is stored and the assistant replies to it as a job of the server: the request
    # ends here, and the run that replies is the run that the response names.
    message = await thread_messages.append_message(
        db, thread=thread, content=body.content, delivery=MessageDelivery.DELIVERED
    )
    run = await _start_reply_or_wait(db, user_id, thread, message)
    if isinstance(run, message_schemas.SendMessageResponse):
        return run
    await dispatcher.commit_and_reply(
        db,
        ReplyJob(
            user_id=user_id,
            message_id=message.id,
            run_id=run.id,
            choices=choices,
        ),
    )
    # What the job wrote, when it was waited for: a message that went to the work of the project
    # names the run of the work, and the run of the assistant is gone.
    message = await async_thread_message_store(db).reads.message(message.id) or message
    taker = message.run_id or run.id
    run = await db.run_sync(lambda sync: run_store(sync).current(taker)) or run
    return await _sent(db, message, run)


@router.post(
    "/threads/{thread_id}/messages",
    status_code=HTTPStatus.CREATED,
    response_model=message_schemas.SendMessageResponse,
    dependencies=[RunRequestLimit],
)
@raises(ErrorCode.BUDGET_EXCEEDED, ErrorCode.INVALID_STATE)
async def send_message(
    thread: OwnedThreadSnapshot,
    policy: Policy,
    db: deps.DbSession,
    idempotent: Idempotent,
    request: Request,
    body: MessageBody,
) -> JSONResponse:
    """201 {message, run}: the run of the assistant that replies to the message while it works,
    which the stream follows. A message about the work then starts a run, or waits as `pending`
    in the run that is unfinished, as the job of the assistant decides."""
    replayed = await idempotent.replay()
    if replayed is not None:
        return replayed
    result = await _send(run_dispatcher(request.app), db, policy, thread, body)
    return await idempotent.remember(HTTPStatus.CREATED, result.model_dump(mode="json"))
