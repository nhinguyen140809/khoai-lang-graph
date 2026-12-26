"""The sending of a message of the user to a thread: the message is stored and handed to the
assistant, which replies to it as a job of the server."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.execution.application.replies.reply_job import ReplyJob
from khoailanggraph.modules.runs import UnfinishedRunExistsError
from khoailanggraph.modules.threads import MessageAuthor, MessageDelivery, NewMessage

if TYPE_CHECKING:
    from khoailanggraph.modules.execution.application.replies.ports import ReplyRuns
    from khoailanggraph.modules.execution.application.replies.reply_recording import (
        ReplyRunRecording,
    )
    from khoailanggraph.modules.projects import ProjectsFacade
    from khoailanggraph.modules.runs import Run, RunChoices, RunPolicy
    from khoailanggraph.modules.threads import (
        AsyncThreadMessageStore,
        ThreadMessage,
        ThreadSnapshot,
    )


class ReplyDispatch(Protocol):
    """Commits what the request wrote and starts the reply of the assistant to its message."""

    async def commit_and_reply(self, job: ReplyJob) -> None:
        """Commit the transaction of the request, then start the reply that `job` names: by a
        worker, as a task of this process, or waited for."""
        ...


@dataclass(frozen=True)
class MessageSendingStores:
    """What sending a message reads and writes, all in the transaction of the request."""

    projects: ProjectsFacade
    messages: AsyncThreadMessageStore
    recorder: ReplyRunRecording
    runs: ReplyRuns
    replies: ReplyDispatch


@dataclass(frozen=True)
class TakenMessage:
    """A message as it is stored after it was sent, and the run that took it."""

    message: ThreadMessage
    run: Run


async def send_message(
    stores: MessageSendingStores,
    policy: RunPolicy,
    thread: ThreadSnapshot,
    content: str,
    choices: RunChoices,
) -> TakenMessage:
    """Store a message of the user and hand it to what replies to it.

    The assistant decides first whether the message belongs to the workflow or to the application.
    A message about the application is replied to and stored, with no run; every other message
    starts a run, or waits as pending in the run that is unfinished.
    """
    await policy.check_message(content, choices)
    user_id = policy.user_id
    # The thread may name any id; only the project of the caller is read, and a thread of another
    # user responds as missing.
    await stores.projects.open_project(thread.project_id, user_id)

    # The message is stored and the assistant replies to it as a job of the server: the request
    # ends here, and the run that replies is the run that the response names. A message that the
    # assistant answers is delivered, so it never becomes the initial intent of the project.
    message = await stores.messages.writes.post(
        thread.id,
        NewMessage(author=MessageAuthor.USER, content=content, delivery=MessageDelivery.DELIVERED),
    )
    try:
        run = await stores.recorder.start(user_id, thread, message)
    except UnfinishedRunExistsError as conflict:
        return await _wait_for_run(stores, message, conflict.existing)
    job = ReplyJob(user_id=user_id, message_id=message.id, run_id=run.id, choices=choices)
    await stores.replies.commit_and_reply(job)
    # What the job wrote, when it was waited for: a message that went to the work of the project
    # names the run of the work, and the run of the assistant is gone.
    message = await stores.messages.reads.message(message.id) or message
    taker = message.run_id or run.id
    return TakenMessage(message=message, run=await stores.runs.run_now(taker) or run)


async def _wait_for_run(
    stores: MessageSendingStores, message: ThreadMessage, run: Run
) -> TakenMessage:
    """A message that waits in the run of its thread that is unfinished.

    The assistant replies to one message of a thread at a time. A message that comes while it
    replies to another waits for that run, and the job of that run replies to it when it ends. This
    request holds the lock of the thread since it numbered the message, and a run of the assistant
    ends under its own lock: it ends after the wait is committed, and sees the message.
    """
    await stores.messages.deliveries.mark_pending([message.id], run.id)
    waiting = await stores.messages.reads.message(message.id)
    return TakenMessage(message=waiting or message, run=run)
