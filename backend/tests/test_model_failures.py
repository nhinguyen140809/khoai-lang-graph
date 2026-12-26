"""Each way a call to a model fails has its own code, told from the errors of the real libraries."""

from __future__ import annotations

from dataclasses import dataclass
from json import JSONDecodeError
from typing import TYPE_CHECKING, Any, cast

import httpx2
import openai
import pytest
from langchain_anthropic.chat_models import AnthropicContextOverflowError
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from langchain_openai.chat_models.base import (
    OpenAIAuthenticationError,
    OpenAIContextOverflowError,
    OpenAIModelNotFoundError,
    OpenAIRateLimitError,
    OpenAIRefusalError,
)
from openai.types.chat import ChatCompletion
from pydantic import BaseModel, ValidationError

from khoailanggraph.modules.model_access.application.client import CheckedModelClient
from khoailanggraph.modules.model_access.domain.call_failures import ProviderCallError
from khoailanggraph.modules.model_access.infrastructure.factory import ServedModel
from khoailanggraph.modules.model_access.infrastructure.langchain_chat_model import (
    LangChainChatModel,
)
from khoailanggraph.modules.model_access.infrastructure.library_errors import failure_of
from khoailanggraph.modules.model_access.infrastructure.providers import (
    AnthropicModelProvider,
    OpenAIModelProvider,
)
from khoailanggraph.shared.agents.chat_messages import UserMessage
from khoailanggraph.shared.agents.closed_fields import SCHEMA_SAYS_ALL
from khoailanggraph.shared.types.errors import AppError, ErrorCode, not_found, run_code_of
from khoailanggraph.shared.types.model_id import ModelId
from support.params import as_params

if TYPE_CHECKING:
    from langchain_core.language_models.chat_models import BaseChatModel

    from khoailanggraph.modules.model_access.infrastructure.providers import ModelProvider

ATTEMPTS = 3
OPENAI = OpenAIModelProvider()
ANTHROPIC = AnthropicModelProvider()


class Answer(BaseModel):
    text: str


def _response(status: int) -> httpx2.Response:
    return httpx2.Response(status, request=httpx2.Request("POST", "https://model.example/v1"))


def _completion() -> ChatCompletion:
    return ChatCompletion(id="1", choices=[], created=0, model="one", object="chat.completion")


def _schema_error() -> ValidationError:
    with pytest.raises(ValidationError) as caught:
        Answer.model_validate({})
    return caught.value


@dataclass(frozen=True)
class FailureCase:
    name: str
    error: Exception
    code: ErrorCode
    calls: int
    """How many times the model is asked before the call fails."""
    pending: str | None = None


CASES = [
    FailureCase("breaks the schema", _schema_error(), ErrorCode.OUTPUT_INVALID, ATTEMPTS),
    FailureCase("not JSON", JSONDecodeError("bad", "{", 0), ErrorCode.OUTPUT_INVALID, ATTEMPTS),
    FailureCase("not parsed", OutputParserException("bad"), ErrorCode.OUTPUT_INVALID, ATTEMPTS),
    FailureCase(
        "cut at the length limit",
        openai.LengthFinishReasonError(completion=_completion()),
        ErrorCode.OUTPUT_INVALID,
        ATTEMPTS,
    ),
    FailureCase("a refusal", OpenAIRefusalError("No."), ErrorCode.REFUSED, 1),
    FailureCase(
        "stopped by the content filter",
        openai.ContentFilterFinishReasonError(completion=_completion()),
        ErrorCode.REFUSED,
        1,
    ),
    FailureCase(
        "too long for OpenAI",
        OpenAIContextOverflowError("too long", response=_response(400), body=None),
        ErrorCode.CONTEXT_OVERFLOW,
        1,
    ),
    FailureCase(
        "too long for Anthropic",
        AnthropicContextOverflowError("too long", response=_response(400), body=None),
        ErrorCode.CONTEXT_OVERFLOW,
        1,
    ),
    FailureCase(
        "wrong key",
        OpenAIAuthenticationError("no", response=_response(401), body=None),
        ErrorCode.PROVIDER_ERROR,
        1,
    ),
    FailureCase(
        "unknown model",
        OpenAIModelNotFoundError("no", response=_response(404), body=None),
        ErrorCode.PROVIDER_ERROR,
        1,
    ),
    FailureCase(
        "too many requests",
        OpenAIRateLimitError("wait", response=_response(429), body=None),
        ErrorCode.PROVIDER_ERROR,
        ATTEMPTS,
    ),
    FailureCase("lost connection", ConnectionError("reset"), ErrorCode.PROVIDER_ERROR, ATTEMPTS),
]


class FailingModel:
    """Fails every call with the same error, and counts the calls."""

    def __init__(self, error: Exception) -> None:
        self.error = error
        self.calls = 0

    def with_structured_output(self, _schema: type[BaseModel]) -> FailingModel:
        return self

    def bind_tools(self, _tools: object, **_options: object) -> FailingModel:
        return self

    def invoke(self, _messages: object, config: object = None) -> object:
        del config
        self.calls += 1
        raise self.error


class AnsweringModel:
    """Gives an answer that can be read, and says only beside it how the answer ended."""

    def __init__(self, metadata: dict[str, str]) -> None:
        self.metadata = metadata
        self.calls = 0

    def with_structured_output(self, _schema: type[BaseModel]) -> AnsweringModel:
        return self

    def invoke(self, _messages: object, config: dict[str, Any]) -> Answer:
        self.calls += 1
        message = AIMessage("", response_metadata=self.metadata)
        for handler in config["callbacks"]:
            handler.on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]))
        return Answer(text="Written.")


def _client(model: object, provider: ModelProvider = OPENAI) -> CheckedModelClient:
    served = ServedModel(ModelId("fake:one"), cast("BaseChatModel", model), provider, None)
    return CheckedModelClient(LangChainChatModel(served), None, max_attempts=ATTEMPTS)


@pytest.mark.parametrize("case", as_params(CASES))
def test_a_failed_call_has_the_code_of_its_cause(case: FailureCase) -> None:
    model = FailingModel(case.error)

    with pytest.raises(AppError) as caught:
        _client(model).structured([UserMessage("Write.")], Answer, SCHEMA_SAYS_ALL)

    assert run_code_of(caught.value) == case.code
    assert model.calls == case.calls
    assert caught.value.__cause__ is case.error


def test_a_turn_with_tools_fails_with_a_code_too() -> None:
    error = OpenAIContextOverflowError("too long", response=_response(400), body=None)

    with pytest.raises(ProviderCallError) as caught:
        _client(FailingModel(error)).turn([UserMessage("Search.")], [Answer])

    assert caught.value.code == ErrorCode.CONTEXT_OVERFLOW


@pytest.mark.parametrize(
    ("provider", "metadata", "code", "calls"),
    [
        (OPENAI, {"finish_reason": "content_filter"}, ErrorCode.REFUSED, 1),
        (OPENAI, {"finish_reason": "length"}, ErrorCode.OUTPUT_INVALID, ATTEMPTS),
        (ANTHROPIC, {"stop_reason": "refusal"}, ErrorCode.REFUSED, 1),
        (ANTHROPIC, {"stop_reason": "max_tokens"}, ErrorCode.OUTPUT_INVALID, ATTEMPTS),
        (
            ANTHROPIC,
            {"stop_reason": "model_context_window_exceeded"},
            ErrorCode.OUTPUT_INVALID,
            ATTEMPTS,
        ),
    ],
)
def test_an_output_that_ended_early_is_not_used(
    provider: ModelProvider, metadata: dict[str, str], code: ErrorCode, calls: int
) -> None:
    model = AnsweringModel(metadata)

    with pytest.raises(AppError) as caught:
        _client(model, provider).structured([UserMessage("Write.")], Answer, SCHEMA_SAYS_ALL)

    assert (caught.value.code, model.calls) == (code, calls)


@pytest.mark.parametrize(
    ("provider", "metadata"),
    [(OPENAI, {"finish_reason": "stop"}), (ANTHROPIC, {"stop_reason": "tool_use"}), (OPENAI, {})],
)
def test_a_complete_output_is_used(provider: ModelProvider, metadata: dict[str, str]) -> None:
    client = _client(AnsweringModel(metadata), provider)

    answer = client.structured([UserMessage("Write.")], Answer, SCHEMA_SAYS_ALL)

    assert answer.text == "Written."


def test_the_message_of_a_provider_error_names_the_error_of_the_library() -> None:
    assert str(failure_of(ConnectionError("reset"), OPENAI)) == "ConnectionError: reset"


@pytest.mark.parametrize("error", [ValueError("x"), not_found("The item does not exist.")])
def test_an_error_that_no_run_has_a_code_for_is_a_node_failure(error: Exception) -> None:
    assert run_code_of(error) == ErrorCode.NODE_FAILED
