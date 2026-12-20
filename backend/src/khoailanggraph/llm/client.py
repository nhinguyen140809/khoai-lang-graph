"""The one way to call a model: every answer is checked, and a wrong one goes back to the model.

A caller gets a `ModelClient`, never the chat model, so that no call can skip the check. It says for
each answer which fields take a value of a list (`SCHEMA_SAYS_ALL` when the schema says everything).
The client never guesses what the model meant. It tells the model what is wrong:

- An answer that breaks its schema cannot be read, so the model writes it again.
- An answer with a value outside a list is kept, and the model chooses that value again. Writing a
  long answer again for one word would cost minutes, and could change the rest of it.

A call that fails for good raises an error with a code (`llm/failures.py`).
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Protocol

import structlog
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel, ConfigDict, Field

from khoailanggraph.llm import factory
from khoailanggraph.llm.failures import (
    EarlyFinishHandler,
    ProviderCallError,
    early_finish_failure,
    failure_of,
)
from khoailanggraph.llm.usage import UsageHandler
from khoailanggraph.shared.agents.closed_fields import open_values
from khoailanggraph.shared.agents.validation_issues import (
    InvalidOutputError,
    describe_issues,
)
from khoailanggraph.shared.observability.tracing import current_span
from khoailanggraph.shared.prompt_files import fill, load_text
from khoailanggraph.shared.types.validation_issue import ValidationIssue

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import BaseMessage

    from khoailanggraph.llm.failures import CallFailure
    from khoailanggraph.llm.providers import ModelProvider
    from khoailanggraph.llm.usage import Usage
    from khoailanggraph.settings import LlmSettings
    from khoailanggraph.shared.agents.closed_fields import ClosedField, OpenValue

type Message = BaseMessage | tuple[str, str]

logger = structlog.get_logger(__name__)

WRITE_AGAIN = load_text(__package__, "_write_again", 1)
CHOOSE_AGAIN = load_text(__package__, "_choose_again", 1)

NOT_THE_SCHEMA = ValidationIssue("The answer does not follow the schema")


class CallMeter(Protocol):
    """Told about every call to a model, the failed ones included, since they cost as well."""

    def before_call(self) -> None:
        """Raise to keep the call from being made."""

    def record_text(self, text: str) -> None:
        """A piece of the text the model is generating."""

    def record_call(self, model_id: str, usage: Usage) -> None:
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


class ModelClient:
    """A model as its callers use it."""

    def __init__(
        self,
        model: BaseChatModel,
        model_id: str,
        provider: ModelProvider,
        meter: CallMeter | None,
        max_attempts: int,
    ) -> None:
        self._model = model
        self._provider = provider
        self._model_id = model_id
        self._meter = meter
        self._max_attempts = max_attempts

    def structured[T: BaseModel](
        self,
        messages: Sequence[Message],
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
        messages: Sequence[Message],
        tools: Sequence[type[BaseModel]],
        options: Mapping[str, str] | None = None,
    ) -> AIMessage:
        """The next message of a conversation in which the model may call `tools`. The caller
        answers a wrong call in the conversation, where the model reads the error."""
        bound = self._model.bind_tools(tools, **(options or {}))
        if self._meter is not None:
            self._meter.before_call()
        handler, started = self._handler(), time.monotonic()
        try:
            return bound.invoke(list(messages), config={"callbacks": [handler]})
        except Exception as exc:
            raise failure_of(exc, self._provider) from exc
        finally:
            self._record(handler, started)

    def _written[T: BaseModel](self, messages: Sequence[Message], schema: type[T]) -> tuple[T, int]:
        """The first answer that follows its schema, and how many attempts it took."""
        asked = list(messages)
        for attempt in range(1, self._max_attempts + 1):
            result = self._attempt(asked, schema)
            if not isinstance(result, InvalidOutputError | ProviderCallError):
                return result, attempt
            logger.warning(
                "model answer failed",
                model=self._model_id,
                schema=schema.__name__,
                attempt=attempt,
                code=result.code,
                error=str(result),
            )
            if attempt == self._max_attempts or not _is_worth_another(result):
                raise result
            if isinstance(result, InvalidOutputError):
                refused = fill(WRITE_AGAIN, {"issues": describe_issues(result.issues)})
                asked = [*messages, HumanMessage(refused)]
        msg = "a model call needs at least one attempt"
        raise ValueError(msg)

    def _choose_again(
        self, messages: Sequence[Message], answer: BaseModel, wrong: Sequence[OpenValue]
    ) -> None:
        """Let the model settle the wrong values in `answer`; those it leaves stay as they are."""
        for value in wrong:
            _tell("answer sent back to the model", value.issue)
        request = fill(CHOOSE_AGAIN, {"issues": describe_issues([v.issue for v in wrong])})
        result = self._attempt(
            [*messages, AIMessage(answer.model_dump_json()), HumanMessage(request)], Choices
        )
        if not isinstance(result, Choices):
            logger.warning("model choice failed", model=self._model_id, error=str(result))
            return
        chosen = {choice.number: choice.value for choice in result.choices}
        for number, value in enumerate(wrong, start=1):
            if number in chosen:
                value.settle(chosen[number])

    def _attempt[T: BaseModel](
        self, messages: Sequence[Message], schema: type[T]
    ) -> T | CallFailure:
        """One call: the answer, or why there is none. What the meter raises goes through, since it
        stops the work and is no failure of the call."""
        if self._meter is not None:
            self._meter.before_call()
        handler, started = self._handler(), time.monotonic()
        finish = EarlyFinishHandler(self._provider)
        result: T | CallFailure
        try:
            answer = self._model.with_structured_output(schema).invoke(
                list(messages), config={"callbacks": [handler, finish]}
            )
            result = answer if isinstance(answer, schema) else InvalidOutputError([NOT_THE_SCHEMA])
        except Exception as exc:  # noqa: BLE001 - the caller decides between the kinds of failure
            result = failure_of(exc, self._provider)
            result.__cause__ = exc
        if finish.found is not None:
            # An answer that ended early is not complete, also when it can be read.
            result = early_finish_failure(finish.found)
        self._record(handler, started)
        return result

    def _handler(self) -> UsageHandler:
        return UsageHandler(on_text=None if self._meter is None else self._meter.record_text)

    def _record(self, handler: UsageHandler, started: float) -> None:
        if self._meter is not None:
            elapsed = int((time.monotonic() - started) * 1000)
            self._meter.record_call(self._model_id, handler.usage(self._model_id, elapsed))


class ModelClients:
    """Gives the client of a model to the code that calls one."""

    def __init__(self, settings: LlmSettings) -> None:
        self._max_attempts = settings.llm_answer_max_attempts

    def of_model(self, model_id: str, meter: CallMeter | None = None) -> ModelClient:
        """The client of a model by its `provider:model` id, with the temperature of the
        provider."""
        return self._client(factory.chat_model_of(model_id), model_id, meter)

    def of_role(
        self,
        agent: str,
        models: Mapping[str, str] | None = None,
        meter: CallMeter | None = None,
    ) -> ModelClient:
        """The client of the model that an agent uses for a run that chose `models`."""
        model_id = factory.resolve_model_id(agent, models)
        return self._client(factory.get_chat_model(agent, models), model_id, meter)

    def _client(self, model: BaseChatModel, model_id: str, meter: CallMeter | None) -> ModelClient:
        provider = factory.provider_of(model_id)
        return ModelClient(model, model_id, provider, meter, self._max_attempts)


def _is_worth_another(failure: CallFailure) -> bool:
    """Whether another attempt may succeed: the model can correct its answer, and a failure of the
    provider may pass."""
    return isinstance(failure, InvalidOutputError) or failure.may_pass


def _tell(event: str, issue: ValidationIssue) -> None:
    """Say in the log and in the trace what happened to a value of an answer."""
    logger.warning(event, path=issue.path, given=issue.given, closest=issue.closest)
    if (span := current_span()) is not None:
        span.add_event(
            "khoai.answer.problem",
            {"khoai.answer.path": issue.path},
            {"khoai.answer.event": event, "khoai.answer.given": issue.given},
        )
