"""The messages of a thread as the API shows them, and the message of the user that a reply
starts from."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.assistant.adapters import UiCommand
from khoailanggraph.modules.execution.infrastructure import message_schemas
from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.modules.runs.adapters import ArtifactRef, ItemRef
from khoailanggraph.modules.threads import MessageAuthor, MessageDelivery, NewMessage
from khoailanggraph.modules.threads.adapters import async_thread_message_store

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.threads import ThreadMessage, ThreadSnapshot


def message_output(message: ThreadMessage) -> message_schemas.Message:
    """A message of a thread in the API, with the records it links to and the commands it asks
    the client to run."""
    return message_schemas.Message(
        id=str(message.id),
        thread_id=str(message.thread_id),
        sequence=message.sequence,
        run_id=str(message.run_id) if message.run_id else None,
        author=message.author,
        agent_role=message.agent_role,
        content=message.content,
        delivery=message.delivery,
        delivered_in_step_id=(
            str(message.delivered_in_step_id) if message.delivered_in_step_id else None
        ),
        artifact_refs=[
            ArtifactRef(
                artifact_id=str(link.artifact_id),
                kind=link.kind,
                title=link.title,
                version=link.version,
            )
            for link in message.artifact_links
        ],
        item_refs=[
            ItemRef(item_id=str(link.item_id), kind=link.kind, key=link.key, version=link.version)
            for link in message.item_links
        ],
        commands=[
            UiCommand(
                command=command.command,
                artifact_id=command.artifact_id,
                item_id=command.item_id,
                label=command.label,
            )
            for command in message.commands
        ],
        created_at=message.created_at,
    )


async def append_message(
    session: AsyncSession,
    *,
    thread: ThreadSnapshot,
    content: str,
    delivery: MessageDelivery = MessageDelivery.STARTED_RUN,
) -> ThreadMessage:
    """The user's chat message, the only way a run starts.

    A message the assistant answers is stored with `delivery="delivered"` and never becomes the
    project's initial intent, because no run reads it; a message stays `pending` while a run is
    still open.
    """
    message = await async_thread_message_store(session).writes.post(
        thread.id, NewMessage(author=MessageAuthor.USER, content=content, delivery=delivery)
    )
    if delivery == MessageDelivery.STARTED_RUN:
        await projects_facade(session).record_initial_message(thread.project_id, message.id)
    return message
