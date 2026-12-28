"""A chat model of LangChain behind the port of the checks: it translates the messages, makes the
call, and reads what the call used and why an answer ended early through the callbacks."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.model_access.application.chat_model import (
    ChatModel,
    ChatModels,
    ModelCallOutcome,
)
from khoailanggraph.modules.model_access.application.client import ModelClients
from khoailanggraph.modules.model_access.domain.call_failures import early_finish_failure
from khoailanggraph.modules.model_access.infrastructure.factory import ModelFactory
from khoailanggraph.modules.model_access.infrastructure.langchain_messages import (
    langchain_messages,
)
from khoailanggraph.modules.model_access.infrastructure.library_errors import (
    EarlyFinishHandler,
    failure_of,
)
from khoailanggraph.modules.model_access.infrastructure.usage_handler import UsageHandler
from khoailanggraph.shared.agents.library_messages import assistant_message
from khoailanggraph.shared.agents.model_client import ReasoningMode
from khoailanggraph.shared.agents.validation_issues import InvalidOutputError
from khoailanggraph.shared.time.system_clock import elapsed_ms, monotonic_now
from khoailanggraph.shared.types.validation_issue import ValidationIssue

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from langchain_core.messages import BaseMessage
    from pydantic import BaseModel

    from khoailanggraph.modules.model_access.application.chat_model import TextSink
    from khoailanggraph.modules.model_access.domain.call_failures import CallFailure
    from khoailanggraph.modules.model_access.domain.model_registry import ModelRegistry
    from khoailanggraph.modules.model_access.infrastructure.factory import ServedModel
    from khoailanggraph.modules.model_access.infrastructure.llm_settings import LlmSettings
    from khoailanggraph.modules.usage import UsageTotals
    from khoailanggraph.shared.agents.chat_messages import AssistantMessage, ChatMessage
    from khoailanggraph.shared.agents.tokens import TokenEstimator
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.types.model_id import ModelId

NOT_THE_SCHEMA = ValidationIssue("The answer does not follow the schema")


class LangChainChatModel(ChatModel):
    """A served model of LangChain, called once for each request of the checks."""

    def __init__(self, model: ServedModel) -> None:
        self._model = model

    @property
    def model_id(self) -> ModelId:
        """The `provider:model` id of the model."""
        return self._model.model_id

    @property
    def token_estimator(self) -> TokenEstimator:
        """Counts the tokens of a text for the model, before it is called."""
        return self._model.estimator

    def structured_answer[T: BaseModel](
        self, messages: Sequence[ChatMessage], schema: type[T], text_sink: TextSink | None
    ) -> ModelCallOutcome[T]:
        """The answer of the model as `schema`. An answer that ended early is a failure, also when
        it can be read."""
        handler, started = UsageHandler(on_text=text_sink), monotonic_now()
        finish = EarlyFinishHandler(self._model.provider)
        result: T | CallFailure
        try:
            answer = self._model.chat.with_structured_output(schema).invoke(
                self._messages(messages), config={"callbacks": [handler, finish]}
            )
            result = answer if isinstance(answer, schema) else InvalidOutputError([NOT_THE_SCHEMA])
        except Exception as exc:  # noqa: BLE001 - the checks decide between the kinds of failure
            result = self._failure_of(exc)
        if finish.found is not None:
            result = early_finish_failure(finish.found)
        return ModelCallOutcome(result, self._usage(handler, started))

    def next_turn(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[type[BaseModel]],
        reasoning: ReasoningMode,
        text_sink: TextSink | None,
    ) -> ModelCallOutcome[AssistantMessage]:
        """The next message of a conversation in which the model may call `tools`."""
        bound = self._model.chat.bind_tools(tools, **self._options_of(reasoning))
        handler, started = UsageHandler(on_text=text_sink), monotonic_now()
        result: AssistantMessage | CallFailure
        try:
            reply = bound.invoke(self._messages(messages), config={"callbacks": [handler]})
            result = assistant_message(reply)
        except Exception as exc:  # noqa: BLE001 - the checks raise the failure
            result = self._failure_of(exc)
        return ModelCallOutcome(result, self._usage(handler, started))

    def _messages(self, messages: Sequence[ChatMessage]) -> list[BaseMessage]:
        """The messages as LangChain sends them to this provider, with its cache marks."""
        return langchain_messages(messages, self._model.provider.cache_mark)

    def _options_of(self, reasoning: ReasoningMode) -> Mapping[str, str]:
        """The options of a call for `reasoning`: those of the profile that leave the reasoning out,
        when the model has any."""
        profile = self._model.profile
        if reasoning is ReasoningMode.OFF and profile is not None:
            return profile.without_reasoning
        return {}

    def _failure_of(self, error: Exception) -> CallFailure:
        failure = failure_of(error, self._model.provider)
        failure.__cause__ = error
        return failure

    def _usage(self, handler: UsageHandler, started: float) -> UsageTotals:
        elapsed = elapsed_ms(started)
        return handler.usage(self._model.profile, elapsed)


class LangChainChatModels(ChatModels):
    """The chat models that a factory builds, each behind the port of the checks."""

    def __init__(self, factory: ModelFactory) -> None:
        self._factory = factory

    @property
    def default_model_id(self) -> ModelId:
        """The model of a caller that names none."""
        return self._factory.default_model_id

    def of_model(self, model_id: ModelId) -> ChatModel:
        """The model of a `provider:model` id, with the temperature of the provider."""
        return LangChainChatModel(self._factory.of_model(model_id))

    def of_role(
        self, agent: AgentRole, models: Mapping[AgentRole, ModelId] | None = None
    ) -> ChatModel:
        """The model an agent uses for a run that chose `models`: the choice of the run, else the
        default of the agent."""
        return LangChainChatModel(self._factory.of_role(agent, models))


def model_clients(registry: ModelRegistry, settings: LlmSettings) -> ModelClients:
    """The clients of the models of the registry, called through LangChain. Each call builds its own
    models, once each."""
    models = LangChainChatModels(ModelFactory(registry, settings))
    return ModelClients(models, settings.llm_answer_max_attempts)
