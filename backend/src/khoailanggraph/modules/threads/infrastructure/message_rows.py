"""How a message of a thread is kept in its row: the links and the commands as JSON."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from khoailanggraph.modules.threads.domain.message import (
    ArtifactLink,
    ItemLink,
    MessageCommand,
    MessageId,
    ThreadMessage,
)
from khoailanggraph.modules.threads.infrastructure.tables import MessageRow
from khoailanggraph.shared.database.json_bytes import json_bytes, read_objects
from khoailanggraph.shared.types.aggregate_ids import ArtifactId, ItemId
from khoailanggraph.shared.types.workflow_kinds import ArtifactKind, ItemKind

if TYPE_CHECKING:
    from collections.abc import Callable

    from pydantic import JsonValue

    from khoailanggraph.modules.threads.domain.message import NewMessage
    from khoailanggraph.shared.types.aggregate_ids import ThreadId


def message_of(row: MessageRow) -> ThreadMessage:
    """The message that a row keeps."""
    return ThreadMessage(
        id=MessageId(row.id),
        thread_id=row.thread_id,
        sequence=row.sequence,
        run_id=row.run_id,
        author=row.author,
        agent_role=row.agent_role,
        content=row.content,
        delivery=row.delivery,
        delivered_in_step_id=row.delivered_in_step_id,
        artifact_links=tuple(_artifact_link(link) for link in read_objects(row.artifact_refs_json)),
        item_links=tuple(_item_link(link) for link in read_objects(row.item_refs_json)),
        commands=tuple(_command(command) for command in read_objects(row.commands_json)),
        created_at=row.created_at,
    )


def row_builder(thread_id: ThreadId, message: NewMessage) -> Callable[[int], MessageRow]:
    """What makes the row of a new message for the sequence it gets."""

    def build(sequence: int) -> MessageRow:
        return MessageRow(
            thread_id=thread_id,
            sequence=sequence,
            run_id=message.run_id,
            author=message.author,
            agent_role=message.agent_role,
            content=message.content,
            delivery=message.delivery,
            artifact_refs_json=json_bytes(
                [
                    {
                        "artifact_id": str(link.artifact_id),
                        "kind": link.kind,
                        "title": link.title,
                        "version": link.version,
                    }
                    for link in message.artifact_links
                ]
            ),
            item_refs_json=json_bytes(
                [
                    {
                        "item_id": str(link.item_id),
                        "kind": link.kind,
                        "key": link.key,
                        "version": link.version,
                    }
                    for link in message.item_links
                ]
            ),
            commands_json=json_bytes(
                [
                    {
                        "command": command.command,
                        "artifact_id": command.artifact_id,
                        "item_id": command.item_id,
                        "label": command.label,
                    }
                    for command in message.commands
                ]
            ),
        )

    return build


def _artifact_link(stored: dict[str, JsonValue]) -> ArtifactLink:
    return ArtifactLink(
        artifact_id=ArtifactId(_uuid(stored["artifact_id"])),
        kind=ArtifactKind(str(stored["kind"])),
        title=str(stored["title"]),
        version=_int(stored["version"]),
    )


def _item_link(stored: dict[str, JsonValue]) -> ItemLink:
    return ItemLink(
        item_id=ItemId(_uuid(stored["item_id"])),
        kind=ItemKind(str(stored["kind"])),
        key=str(stored["key"]),
        version=_int(stored["version"]),
    )


def _command(stored: dict[str, JsonValue]) -> MessageCommand:
    return MessageCommand(
        command=str(stored["command"]),
        artifact_id=_text_or_none(stored.get("artifact_id")),
        item_id=_text_or_none(stored.get("item_id")),
        label=_text_or_none(stored.get("label")),
    )


def _uuid(stored: JsonValue) -> UUID:
    return UUID(str(stored))


def _int(stored: JsonValue) -> int:
    if isinstance(stored, bool) or not isinstance(stored, int):
        msg = f"a stored version is not a whole number: {stored!r}"
        raise TypeError(msg)
    return stored


def _text_or_none(stored: JsonValue) -> str | None:
    return None if stored is None else str(stored)
