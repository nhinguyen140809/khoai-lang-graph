"""A model as its callers use it, whichever provider serves it.

The callers that ask a model (the steps of a workflow, the assistant) depend on this interface; the
model access implements it, and checks every answer before a caller reads it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from langchain_core.messages import AIMessage, BaseMessage
    from pydantic import BaseModel

    from khoailanggraph.shared.agents.closed_fields import ClosedField
    from khoailanggraph.shared.agents.tokens import TokenEstimator
    from khoailanggraph.shared.types.model_id import ModelId

# A message to the model: one of LangChain, or a `(role, text)` pair.
type Message = BaseMessage | tuple[str, str]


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

    @property
    def options_without_reasoning(self) -> Mapping[str, str]:
        """The options of `turn` that make the model answer a small task at once, without its
        reasoning. Empty for a model that cannot do that."""
        ...

    def structured[T: BaseModel](
        self,
        messages: Sequence[Message],
        schema: type[T],
        closed_fields: Sequence[ClosedField],
    ) -> T:
        """The answer of the model as `schema`, with an allowed value in every closed field."""
        ...

    def turn(
        self,
        messages: Sequence[Message],
        tools: Sequence[type[BaseModel]],
        options: Mapping[str, str] | None = None,
    ) -> AIMessage:
        """The next message of a conversation in which the model may call `tools`."""
        ...
