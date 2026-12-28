"""A model client that answers from a script, for the tests of the agent loop and its callers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.shared.agents.model_client import ModelClient, ReasoningMode
from khoailanggraph.shared.agents.tokens import TokenEstimator
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from collections.abc import Sequence

    from pydantic import BaseModel

    from khoailanggraph.shared.agents.chat_messages import AssistantMessage, ChatMessage
    from khoailanggraph.shared.agents.closed_fields import ClosedField

# Counts the tokens of a text in the tests: about four characters each.
CHARS_PER_TOKEN = 4


class FakeModelClient(ModelClient):
    """A model that answers each turn with the next of the given messages, raises a given error,
    and keeps what it read in each turn."""

    def __init__(self, *replies: AssistantMessage | Exception) -> None:
        self.replies = list(replies)
        self.read: list[list[ChatMessage]] = []

    @property
    def model_id(self) -> ModelId:
        return ModelId("fake:script")

    @property
    def token_estimator(self) -> TokenEstimator:
        return TokenEstimator(CHARS_PER_TOKEN)

    def structured[T: BaseModel](
        self, messages: Sequence[ChatMessage], schema: type[T], closed_fields: Sequence[ClosedField]
    ) -> T:
        raise NotImplementedError

    def turn(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[type[BaseModel]],
        reasoning: ReasoningMode = ReasoningMode.DEFAULT,
    ) -> AssistantMessage:
        self.read.append(list(messages))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply
