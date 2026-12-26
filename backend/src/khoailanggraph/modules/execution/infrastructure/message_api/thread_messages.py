"""The messages of a thread as the API shows them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.assistant.adapters import UiCommand
from khoailanggraph.modules.execution.infrastructure.message_api import message_schemas
from khoailanggraph.modules.runs.adapters import ArtifactRef, ItemRef

if TYPE_CHECKING:
    from khoailanggraph.modules.threads import ThreadMessage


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
