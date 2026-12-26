"""The rules of the delivery of a message of the user."""

from __future__ import annotations

from uuid import uuid4

import pytest

from khoailanggraph.modules.threads.domain.message import MessageDelivery, MessageId
from khoailanggraph.modules.threads.domain.thread_user_message import ThreadUserMessage
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from khoailanggraph.shared.types.errors import AppError, ErrorCode


def _message(delivery: MessageDelivery, *, read_in_step: bool = False) -> ThreadUserMessage:
    return ThreadUserMessage(
        id=MessageId(uuid4()),
        delivery=delivery,
        run_id=RunId(uuid4()),
        delivered_in_step_id=uuid4() if read_in_step else None,
    )


def test_a_message_that_the_assistant_read_may_go_to_a_run_of_the_work() -> None:
    message = _message(MessageDelivery.DELIVERED)
    run_id = RunId(uuid4())

    message.start_run(run_id)

    assert (message.delivery, message.run_id) == (MessageDelivery.STARTED_RUN, run_id)


def test_a_message_that_a_step_read_waits_for_no_other_run() -> None:
    message = _message(MessageDelivery.DELIVERED, read_in_step=True)

    with pytest.raises(AppError) as raised:
        message.wait_for_run(RunId(uuid4()))

    assert raised.value.code == ErrorCode.INVALID_STATE


def test_a_message_that_a_lost_step_read_waits_again() -> None:
    message = _message(MessageDelivery.DELIVERED, read_in_step=True)

    message.take_back()

    assert (message.delivery, message.delivered_in_step_id) == (MessageDelivery.PENDING, None)


def test_an_undelivered_message_is_never_delivered() -> None:
    message = _message(MessageDelivery.UNDELIVERED)

    message.give_up()
    with pytest.raises(AppError) as raised:
        message.deliver(uuid4())

    assert (message.delivery, raised.value.code) == (
        MessageDelivery.UNDELIVERED,
        ErrorCode.INVALID_STATE,
    )
