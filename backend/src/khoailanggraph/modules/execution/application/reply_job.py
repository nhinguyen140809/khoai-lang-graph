"""The message that a reply of the assistant works on."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from khoailanggraph.modules.runs import RunChoices

if TYPE_CHECKING:
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.threads import MessageId, ThreadMessage, ThreadSnapshot
    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.types.user_id import UserId


@dataclass(frozen=True)
class ReplyJob:
    """A message to reply to, and the run of the assistant that replies to it."""

    user_id: UserId
    message_id: MessageId
    run_id: RunId
    choices: RunChoices = field(default_factory=RunChoices)


@dataclass(frozen=True)
class SentMessage:
    """A message of a user, with the thread and the project it was sent in, and what its sender
    chose for a run that it may start."""

    user_id: UserId
    thread: ThreadSnapshot
    project: ProjectSnapshot
    message: ThreadMessage
    choices: RunChoices
