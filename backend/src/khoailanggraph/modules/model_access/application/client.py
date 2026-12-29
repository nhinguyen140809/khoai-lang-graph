"""The one way to call a model: every answer is checked, and a wrong one goes back to the model.

A caller gets a `ModelClient`, never the chat model, so that no call can skip the check. It says for
each answer which fields take a value of a list (`SCHEMA_SAYS_ALL` when the schema says everything).
The client never guesses what the model meant. It tells the model what is wrong:

- An answer that breaks its schema cannot be read, so the model writes it again.
- An answer with a value outside a list is kept, and the model chooses that value again. Writing a
  long answer again for one word would cost minutes, and could change the rest of it.

A call that fails for good raises an error with a code (`failures.py`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

import structlog
from pydantic import BaseModel, ConfigDict, Field

from khoailanggraph.modules.model_access.domain.call_failures import (
    ProviderCallError,
    is_worth_another,
)
from khoailanggraph.shared.agents.chat_messages import AssistantMessage, UserMessage
from khoailanggraph.shared.agents.closed_fields import open_values
from khoailanggraph.shared.agents.model_client import ModelClient, ReasoningMode
from khoailanggraph.shared.agents.validation_issues import (
    InvalidOutputError,
    describe_issues,
)
from khoailanggraph.shared.files.prompt_files import fill, load_text
from khoailanggraph.shared.observability.tracing import current_span

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.model_access.application.chat_model import (
        ChatModel,
        ChatModels,
        ModelCallOutcome,
        TextSink,
    )
    from khoailanggraph.modules.model_access.domain.call_failures import CallFailure
    from khoailanggraph.modules.usage import UsageTotals
    from khoailanggraph.shared.agents.chat_messages import ChatMessage
    from khoailanggraph.shared.agents.closed_fields import ClosedField, OpenValue
    from khoailanggraph.shared.agents.tokens import TokenEstimator
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.types.model_id import ModelId
    from khoailanggraph.shared.types.validation_issue import ValidationIssue

logger = structlog.get_logger(__name__)

WRITE_AGAIN = load_text(__package__, "_write_again", 1)
CHOOSE_AGAIN = load_text(__package__, "_choose_again", 1)


class ModelCallHooks(Protocol):
    """Told about every call to a model, the failed ones included, since they cost as well."""

    def before_call(self) -> None:
        """Raise to keep the call from being made."""

    def on_text(self, text: str) -> None:
        """A piece of the text the model is generating."""

    def after_call(self, model_id: ModelId, usage: UsageTotals) -> None:
        """What the call used."""


class Choice(BaseModel):
    """The value for one number of the list."""

    model_config = ConfigDict(extra="forbid")

    number: int
    value: str | None = Field(description="An allowed value, or null where the list offers it.")


class Choices(BaseModel):
    """The values that replace the ones that are not allowed."""

    model_config = ConfigDict(extra="forbid")

    choices: list[Choice]


class CheckedModelClient(ModelClient):
    """A chat model as its callers use it: each answer checked, each call reported to the hooks of
    its caller."""

    def __init__(
        self, model: ChatModel, call_hooks: ModelCallHooks | None, max_attempts: int
    ) -> None:
        self._model = model
        self._call_hooks = call_hooks
        self._max_attempts = max_attempts

    @property
    def model_id(self) -> ModelId:
        """The `provider:model` id of the model."""
        return self._model.model_id

    @property
    def token_estimator(self) -> TokenEstimator:
        """Counts the tokens of a text for the model, before it is called."""
        return self._model.token_estimator

    def structured[T: BaseModel](
        self,
        messages: Sequence[ChatMessage],
        schema: type[T],
        closed_fields: Sequence[ClosedField],
    ) -> T:
        """The answer of the model as `schema`, with an allowed value in every closed field.

        The attempts cover the whole answer: those to write it and those to choose a value again.
        Raises `InvalidOutputError` when the model gives no usable answer in them, and
        `ProviderCallError` when the last attempt got no answer, or when no other attempt can get
        one."""
        answer, attempts = self._written(messages, schema)
        while (wrong := open_values(answer, closed_fields)) and attempts < self._max_attempts:
            attempts += 1
            self._choose_again(messages, answer, wrong)
        for value in wrong:
            _tell("answer settled without the model", value.issue)
            value.give_up()
        return answer

    def turn(
        self,
        messages: Sequence[ChatMessage],
        tools: Sequence[type[BaseModel]],
        reasoning: ReasoningMode = ReasoningMode.DEFAULT,
    ) -> AssistantMessage:
        """The next message of a conversation in which the model may call `tools`. The caller
        answers a wrong call in the conversation, where the model reads the error; a call that got
        no answer is made again, as often as an answer is."""
        names = ", ".join(tool.__name__ for tool in tools)
        for attempt in range(1, self._max_attempts + 1):
            self._before_call()
            outcome = self._model.next_turn(messages, tools, reasoning, self._text_sink())
            result = self._recorded(outcome)
            if not isinstance(result, InvalidOutputError | ProviderCallError):
                return result
            self._tell_failure(result, attempt, names)
            if attempt == self._max_attempts or not is_worth_another(result):
                raise result
        msg = "a model call needs at least one attempt"
        raise ValueError(msg)

    def _written[T: BaseModel](
        self, messages: Sequence[ChatMessage], schema: type[T]
    ) -> tuple[T, int]:
        """The first answer that follows its schema, and how many attempts it took."""
        asked = list(messages)
        for attempt in range(1, self._max_attempts + 1):
            result = self._attempt(asked, schema)
            if not isinstance(result, InvalidOutputError | ProviderCallError):
                return result, attempt
            self._tell_failure(result, attempt, schema.__name__)
            if attempt == self._max_attempts or not is_worth_another(result):
                raise result
            if isinstance(result, InvalidOutputError):
                refused = fill(WRITE_AGAIN, {"issues": describe_issues(result.issues)})
                asked = [*messages, UserMessage(refused)]
        msg = "a model call needs at least one attempt"
        raise ValueError(msg)

    def _tell_failure(self, failure: CallFailure, attempt: int, asked_for: str) -> None:
        """Log an attempt that got no usable answer, with the schema or the tools it asked for."""
        logger.warning(
            "model answer failed",
            model=self.model_id,
            schema=asked_for,
            attempt=attempt,
            code=failure.code,
            error=str(failure),
        )

    def _choose_again(
        self, messages: Sequence[ChatMessage], answer: BaseModel, wrong: Sequence[OpenValue]
    ) -> None:
        """Let the model settle the wrong values in `answer`; those it leaves stay as they are."""
        for value in wrong:
            _tell("answer sent back to the model", value.issue)
        request = fill(CHOOSE_AGAIN, {"issues": describe_issues([v.issue for v in wrong])})
        result = self._attempt(
            [*messages, AssistantMessage(text=answer.model_dump_json()), UserMessage(request)],
            Choices,
        )
        if not isinstance(result, Choices):
            logger.warning("model choice failed", model=self.model_id, error=str(result))
            return
        chosen = {choice.number: choice.value for choice in result.choices}
        for number, value in enumerate(wrong, start=1):
            if number in chosen:
                value.settle(chosen[number])

    def _attempt[T: BaseModel](
        self, messages: Sequence[ChatMessage], schema: type[T]
    ) -> T | CallFailure:
        """One call: the answer, or why there is none. What the hooks raise goes through, since it
        stops the work and is no failure of the call."""
        self._before_call()
        return self._recorded(self._model.structured_answer(messages, schema, self._text_sink()))

    def _before_call(self) -> None:
        if self._call_hooks is not None:
            self._call_hooks.before_call()

    def _text_sink(self) -> TextSink | None:
        return None if self._call_hooks is None else self._call_hooks.on_text

    def _recorded[T](self, outcome: ModelCallOutcome[T]) -> T | CallFailure:
        """The result of a call, once the hooks know what it used."""
        if self._call_hooks is not None:
            self._call_hooks.after_call(self.model_id, outcome.usage)
        return outcome.result


class ModelClients:
    """Gives the client of a model to the code that calls one."""

    def __init__(self, models: ChatModels, max_attempts: int) -> None:
        self._models = models
        self._max_attempts = max_attempts

    @property
    def default_model_id(self) -> ModelId:
        """The model of a caller that names none."""
        return self._models.default_model_id

    def of_model(self, model_id: ModelId, call_hooks: ModelCallHooks | None = None) -> ModelClient:
        """The client of a model by its `provider:model` id, with the temperature of the
        provider."""
        return CheckedModelClient(self._models.of_model(model_id), call_hooks, self._max_attempts)

    def of_role(
        self,
        agent: AgentRole,
        models: Mapping[AgentRole, ModelId] | None = None,
        call_hooks: ModelCallHooks | None = None,
    ) -> ModelClient:
        """The client of the model that an agent uses for a run that chose `models`."""
        return CheckedModelClient(
            self._models.of_role(agent, models), call_hooks, self._max_attempts
        )


def _tell(event: str, issue: ValidationIssue) -> None:
    """Say in the log and in the trace what happened to a value of an answer."""
    logger.warning(event, path=issue.path, given=issue.given, closest=issue.closest)
    if (span := current_span()) is not None:
        span.add_event(
            "khoai.answer.problem",
            {"khoai.answer.path": issue.path},
            {"khoai.answer.event": event, "khoai.answer.given": issue.given},
        )
