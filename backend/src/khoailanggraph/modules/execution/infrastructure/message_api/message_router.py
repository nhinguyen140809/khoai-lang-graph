"""The routes of the messages of a thread: a message starts the run that replies to it."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse  # noqa: TC002 - FastAPI reads the annotation at run time
from pydantic import BaseModel, ConfigDict

from khoailanggraph.modules.execution.application.replies import message_sending
from khoailanggraph.modules.execution.application.replies.message_sending import (
    MessageSendingStores,
    ReplyDispatch,
    TakenMessage,
)
from khoailanggraph.modules.execution.infrastructure.factories import RUN_DISPATCHER
from khoailanggraph.modules.execution.infrastructure.message_api import (
    message_schemas,
    thread_messages,
)
from khoailanggraph.modules.execution.infrastructure.replies.reply_run_recording import (
    reply_run_recording,
)
from khoailanggraph.modules.execution.infrastructure.replies.replying import SqlReplyRuns
from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.modules.runs import RunChoices
from khoailanggraph.modules.runs.adapters import (
    Policy,
    RunRequestLimit,
    run_output,
    usage_of_run,
)
from khoailanggraph.modules.threads.adapters import (
    OwnedThreadSnapshot,
    OwnsThread,
    async_thread_message_store,
)
from khoailanggraph.shared.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.idempotent_requests.idempotency import Idempotent  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.responses.pages import DEFAULT_LIMIT, Cursor, Page, PageLimit
from khoailanggraph.shared.http.state.app_state import state_of
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.aggregate_ids import ThreadId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.kernel.run_defaults_schema import RunDefaultsSchema
from khoailanggraph.shared.types.errors import ErrorCode
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from fastapi import FastAPI

    from khoailanggraph.modules.execution.application.replies.reply_job import ReplyJob
    from khoailanggraph.modules.execution.infrastructure.background import (
        BackgroundRunDispatcher,
    )
    from khoailanggraph.shared.database.session_types import AsyncSession

router = APIRouter(tags=["runs"])


def run_dispatcher(app: FastAPI) -> BackgroundRunDispatcher:
    """What starts the runs and the replies of the app."""
    return state_of(app, RUN_DISPATCHER)


class _SessionReplyDispatch(ReplyDispatch):
    """Commits the session of the request and starts the reply through the dispatcher of the app."""

    def __init__(self, dispatcher: BackgroundRunDispatcher, session: AsyncSession) -> None:
        self._dispatcher = dispatcher
        self._session = session

    async def commit_and_reply(self, job: ReplyJob) -> None:
        """See the port."""
        await self._dispatcher.commit_and_reply(self._session, job)


def _message_sending_stores(
    session: AsyncSession, dispatcher: BackgroundRunDispatcher
) -> MessageSendingStores:
    """What sending a message reads and writes, over the session of the request."""
    return MessageSendingStores(
        projects=projects_facade(session),
        messages=async_thread_message_store(session),
        recorder=reply_run_recording(session),
        runs=SqlReplyRuns(session),
        replies=_SessionReplyDispatch(dispatcher, session),
    )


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


async def _taken_message_response(
    db: AsyncSession, taken: TakenMessage
) -> message_schemas.SendMessageResponse:
    """The response for a message: the message, and the run that took it."""
    return message_schemas.SendMessageResponse(
        message=thread_messages.message_output(taken.message),
        run=run_output(taken.run, await usage_of_run(db, taken.run.id)),
    )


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
    run_config = body.run_config
    choices = RunChoices(
        run_defaults=None if run_config is None else run_config.to_run_defaults(),
        models=body.models,
    )
    stores = _message_sending_stores(db, run_dispatcher(request.app))
    taken = await message_sending.send_message(stores, policy, thread, body.content, choices)
    response = await _taken_message_response(db, taken)
    return await idempotent.remember(HTTPStatus.CREATED, response.model_dump(mode="json"))
