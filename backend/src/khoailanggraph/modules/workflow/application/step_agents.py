"""The ways in which the model of an agent role reaches the result of a step.

The node of a role builds the messages of its prompt and reads the work that the agent hands in;
how the agent gets there is the strategy that the workflow definition names for the role.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence

    from pydantic import BaseModel

    from khoailanggraph.shared.agents.chat_messages import ChatMessage
    from khoailanggraph.shared.agents.closed_fields import ClosedField
    from khoailanggraph.shared.agents.model_client import ModelClient


class StepAgent[T: BaseModel](Protocol):
    """The model of a role working through one step, from the messages of its prompt to the work it
    hands in."""

    def hand_in(self, messages: Sequence[ChatMessage]) -> T:
        """The work of the step, checked against its schema."""
        ...


class StructuredOutputAgent[T: BaseModel](StepAgent[T]):
    """An agent that answers once: its structured output is the work it hands in."""

    def __init__(
        self, client: ModelClient, schema: type[T], closed_fields: Sequence[ClosedField]
    ) -> None:
        self._client = client
        self._schema = schema
        self._closed_fields = closed_fields

    def hand_in(self, messages: Sequence[ChatMessage]) -> T:
        """The checked answer of the model as the schema of the step."""
        return self._client.structured(messages, self._schema, self._closed_fields)
