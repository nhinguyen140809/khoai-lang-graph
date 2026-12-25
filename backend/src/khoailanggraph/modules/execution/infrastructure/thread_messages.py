"""The messages of a thread as the API shows them, and the message of the user that a reply
starts from."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.assistant.infrastructure.schemas import UiCommand
from khoailanggraph.modules.execution.infrastructure import message_schemas
from khoailanggraph.modules.projects import projects_facade
from khoailanggraph.modules.runs.infrastructure import schemas
from khoailanggraph.modules.threads import MessageAuthor, MessageDelivery
from khoailanggraph.modules.threads.infrastructure.sequence import add_message
from khoailanggraph.modules.threads.infrastructure.tables import MessageRow
from khoailanggraph.shared.database.json_bytes import read_list
from khoailanggraph.shared.system_clock import utcnow

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.threads.infrastructure.tables import ThreadRow


def message_output(row: MessageRow) -> message_schemas.Message:  # noqa: D103 - older than the rule
    return message_schemas.Message(
        id=str(row.id),
        thread_id=str(row.thread_id),
        sequence=row.sequence,
        run_id=str(row.run_id) if row.run_id else None,
        author=row.author,
        agent_role=row.agent_role,
        content=row.content,
        delivery=row.delivery,
        delivered_in_step_id=str(row.delivered_in_step_id) if row.delivered_in_step_id else None,
        artifact_refs=[
            schemas.ArtifactRef.model_validate(ref) for ref in read_list(row.artifact_refs_json)
        ],
        item_refs=[schemas.ItemRef.model_validate(ref) for ref in read_list(row.item_refs_json)],
        commands=[UiCommand.model_validate(command) for command in read_list(row.commands_json)],
        created_at=row.created_at,
    )


async def append_message(
    session: AsyncSession,
    *,
    thread: ThreadRow,
    content: str,
    delivery: MessageDelivery = MessageDelivery.STARTED_RUN,
) -> MessageRow:
    """The user's chat message, the only way a run starts (§5).

    A message the assistant answers is stored with `delivery="delivered"` and never becomes the
    project's initial intent, because no run reads it.
    """
    row = await add_message(
        session,
        thread.id,
        lambda sequence: MessageRow(
            thread_id=thread.id,
            sequence=sequence,
            author=MessageAuthor.USER,
            content=content,
            delivery=delivery,  # "pending" while a run is still open
        ),
    )
    thread.last_message_at = utcnow()
    await session.flush()
    if delivery == MessageDelivery.STARTED_RUN:
        await projects_facade(session).record_initial_message(thread.project_id, row.id)
    return row
