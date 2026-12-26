"""What the checks of the answers ask of a chat model: one call in, one outcome out.

A call never raises for a failure of the model or of its provider: the outcome carries the failure
beside what the call used, since a failed call costs as well.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from pydantic import BaseModel

    from khoailanggraph.modules.model_access.domain.call_failures import CallFailure
    from khoailanggraph.modules.usage import UsageTotals
    from khoailanggraph.shared.agents.chat_messages import AssistantMessage, ChatMessage
    from khoailanggraph.shared.agents.model_client import ReasoningMode
    from khoailanggraph.shared.agents.tokens import TokenEstimator
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.types.model_id import ModelId

# Takes each piece of the text that the model generates, while it is generated.
type TextSink = Callable[[str], None]


@dataclass(frozen=True)
class ModelCallOutcome[T]:
    """One call to a model: its answer, or why there is none, and what the call used."""

    result: T | CallFailure
    usage: UsageTotals


class ChatModel(Protocol):
    """One model, ready to be called."""

    @property
    def model_id(self) -> ModelId:
        """The `provider:model` id of the model."""
        ...

    @property
    def token_estimator(self) -> TokenEstimator:
        """Counts the tokens of a text for the model, before it is called."""
        ...

    def structured_answer[T: BaseModel](
        self, messages: Sequence[ChatMessage], schema: type[T], text_sink: TextSink | None
    ) -> ModelCallOutcome[T]:
        """The answer of the model as `schema`. An answer that ended early is a failure, also when
        it can be read."""
        ...

    def next_turn(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[type[BaseModel]],
        reasoning: ReasoningMode,
        text_sink: TextSink | None,
    ) -> ModelCallOutcome[AssistantMessage]:
        """The next message of a conversation in which the model may call `tools`."""
        ...


class ChatModels(Protocol):
    """Gives the chat model of a model id or of an agent role."""

    @property
    def default_model_id(self) -> ModelId:
        """The model of a caller that names none."""
        ...

    def of_model(self, model_id: ModelId) -> ChatModel:
        """The model of a `provider:model` id, with the temperature of the provider."""
        ...

    def of_role(
        self, agent: AgentRole, models: Mapping[AgentRole, ModelId] | None = None
    ) -> ChatModel:
        """The model an agent uses for a run that chose `models`: the choice of the run, else the
        default of the agent."""
        ...
