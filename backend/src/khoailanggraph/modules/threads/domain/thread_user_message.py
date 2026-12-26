"""A message of the user in a thread, as the threads change what became of it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.threads.domain import messages
from khoailanggraph.modules.threads.domain.message import MessageDelivery
from khoailanggraph.shared.types.errors import invalid_state

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.threads.domain.message import MessageId
    from khoailanggraph.shared.kernel.aggregate_ids import RunId


@dataclass(slots=True, kw_only=True)
class ThreadUserMessage:
    """A message of the user, with the run it belongs to and what became of it there.

    Its delivery: a message waits for a run (`pending`) or starts one (`started_run`); a step reads
    it (`delivered`), or the run ends before one does (`undelivered`). A message that the
    assistant read without a step of the work is `delivered` with no step, and may still go to
    the work. A message that a step read goes to another run only once it leaves its run, and an
    undelivered one changes no more. A change that the delivery does not allow raises
    `invalid_state`; a change to the state that the message is in changes nothing."""

    id: MessageId
    delivery: MessageDelivery
    run_id: RunId | None
    delivered_in_step_id: UUID | None

    def start_run(self, run_id: RunId) -> None:
        """The message started the run."""
        if self.delivery is MessageDelivery.STARTED_RUN and self.run_id == run_id:
            return
        self._check_free()
        self.delivery = MessageDelivery.STARTED_RUN
        self.run_id = run_id

    def wait_for_run(self, run_id: RunId) -> None:
        """The message waits for the run, which is not finished."""
        self._check_free()
        self.delivery = MessageDelivery.PENDING
        self.run_id = run_id

    def join_run(self, run_id: RunId) -> None:
        """The message belongs to the run, and what became of it stays."""
        self._check_free()
        self.run_id = run_id

    def deliver(self, step_id: UUID | None) -> None:
        """A step read the message that waited; without a step, it was read where no step keeps
        it."""
        if self.delivery is MessageDelivery.DELIVERED and self.delivered_in_step_id == step_id:
            return
        self._check_delivery(MessageDelivery.PENDING)
        self.delivery = MessageDelivery.DELIVERED
        self.delivered_in_step_id = step_id

    def take_back(self) -> None:
        """The step that read the message was lost: the message waits again."""
        if self.delivery is MessageDelivery.PENDING:
            return
        self._check_delivery(MessageDelivery.DELIVERED)
        self.delivery = MessageDelivery.PENDING
        self.delivered_in_step_id = None

    def give_up(self) -> None:
        """The run that the message waited for ended before a step read it."""
        if self.delivery is MessageDelivery.UNDELIVERED:
            return
        self._check_delivery(MessageDelivery.PENDING)
        self.delivery = MessageDelivery.UNDELIVERED

    def leave_run(self) -> None:
        """The message that was read belongs to no run and to no step, before it is handed on."""
        self._check_delivery(MessageDelivery.DELIVERED)
        self.run_id = None
        self.delivered_in_step_id = None

    def _check_free(self) -> None:
        """A message waits, or was read where no step keeps it."""
        if self.delivery is MessageDelivery.PENDING or (
            self.delivery is MessageDelivery.DELIVERED and self.delivered_in_step_id is None
        ):
            return
        self._refuse()

    def _check_delivery(self, delivery: MessageDelivery) -> None:
        if self.delivery is not delivery:
            self._refuse()

    def _refuse(self) -> None:
        raise invalid_state(messages.DELIVERY_CHANGE_REFUSED.format(delivery=self.delivery))
