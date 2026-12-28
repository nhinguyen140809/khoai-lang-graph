"""A model as its callers use it, whichever provider serves it.

The callers that ask a model (the steps of a workflow, the assistant) depend on this interface; the
model access implements it, and checks every answer before a caller reads it.
"""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence

    from pydantic import BaseModel

    from khoailanggraph.shared.agents.chat_messages import AssistantMessage, ChatMessage
    from khoailanggraph.shared.agents.closed_fields import ClosedField
    from khoailanggraph.shared.agents.tokens import TokenEstimator
    from khoailanggraph.shared.types.model_id import ModelId


# Asks the model, which may call the tools it is bound to, for the next message of a conversation.
type Chat = Callable[[list[ChatMessage]], AssistantMessage]


class ReasoningMode(StrEnum):
    """How the model reasons before it answers a turn."""

    # As the model is set up to reason.
    DEFAULT = "default"
    # At once, without its reasoning, for a small task. A model that cannot leave its reasoning out
    # reasons as usual.
    OFF = "off"


class ModelClient(Protocol):
    """One model, with its answers checked."""

    @property
    def model_id(self) -> ModelId:
        """The `provider:model` id of the model."""
        ...

    @property
    def token_estimator(self) -> TokenEstimator:
        """Counts the tokens of a text for the model, before it is called."""
        ...

    def structured[T: BaseModel](
        self,
        messages: Sequence[ChatMessage],
        schema: type[T],
        closed_fields: Sequence[ClosedField],
    ) -> T:
        """The answer of the model as `schema`, with an allowed value in every closed field."""
        ...

    def turn(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[type[BaseModel]],
        reasoning: ReasoningMode = ReasoningMode.DEFAULT,
    ) -> AssistantMessage:
        """The next message of a conversation in which the model may call `tools`."""
        ...
