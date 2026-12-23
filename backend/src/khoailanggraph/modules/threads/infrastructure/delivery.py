"""Which step of a run took in a message of the user."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.threads.domain.message import MessageDelivery
from khoailanggraph.modules.threads.infrastructure.tables import MessageRow

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.orm import Session


def take_back_from_step(session: Session, step_id: UUID) -> None:
    """The messages that a step took in wait again: the step was lost."""
    for message in session.scalars(
        select(MessageRow).where(MessageRow.delivered_in_step_id == step_id)
    ).all():
        message.delivery = MessageDelivery.PENDING
        message.delivered_in_step_id = None
