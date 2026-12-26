"""What went wrong in a call to a model, as an error with a code.

A caller, and the error of a run, can so tell an answer that cannot be used from a refusal, an input
that is too long and a provider that fails. Only the errors that every library shares are read here;
what is special about a provider comes from its adapter.
"""

from __future__ import annotations

from json import JSONDecodeError
from typing import TYPE_CHECKING

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.exceptions import ContextOverflowError, ModelError, OutputParserException
from pydantic import ValidationError

from khoailanggraph.modules.model_access.infrastructure.providers import EarlyFinish
from khoailanggraph.shared.agents.validation_issues import InvalidOutputError, issues_of
from khoailanggraph.shared.types.errors import AppError, ErrorCode
from khoailanggraph.shared.types.validation_issue import ValidationIssue

if TYPE_CHECKING:
    from langchain_core.outputs import LLMResult

    from khoailanggraph.modules.model_access.infrastructure.providers import ModelProvider

CUT = ValidationIssue(
    "The answer was cut because it was too long. Write it shorter and do not repeat yourself"
)
NOT_JSON = ValidationIssue("The answer is not valid JSON")
REFUSED = "The model refused to answer."


class ProviderCallError(AppError):
    """`provider_error`, or a more exact code: the provider gave no answer. `may_pass` says that the
    same call may succeed when it is made again."""

    def __init__(self, code: ErrorCode, detail: str, *, may_pass: bool) -> None:
        super().__init__(code, detail)
        self.may_pass = may_pass


type CallFailure = InvalidOutputError | ProviderCallError


class EarlyFinishHandler(BaseCallbackHandler):
    """Keeps why an answer ended early, when the provider says so beside the answer."""

    def __init__(self, provider: ModelProvider) -> None:
        self._provider = provider
        self.found: EarlyFinish | None = None

    def on_llm_end(self, response: LLMResult, **kwargs: object) -> None:
        """The answer has ended."""
        del kwargs
        for generations in response.generations:
            for generation in generations:
                message = getattr(generation, "message", None)
                metadata = getattr(message, "response_metadata", {})
                self.found = self.found or self._provider.early_finish_in(metadata)


def early_finish_failure(finish: EarlyFinish) -> CallFailure:
    """The failure of an answer that ended early. The model can write a shorter answer, but it
    refuses the same question again."""
    if finish is EarlyFinish.LENGTH:
        return InvalidOutputError([CUT])
    return ProviderCallError(ErrorCode.REFUSED, REFUSED, may_pass=False)


def failure_of(error: Exception, provider: ModelProvider) -> CallFailure:
    """The error of a library as an error of the application."""
    if (finish := provider.early_finish_of(error)) is not None:
        return early_finish_failure(finish)
    if isinstance(error, ValidationError):
        return InvalidOutputError(issues_of(error))
    if isinstance(error, OutputParserException | JSONDecodeError):
        return InvalidOutputError([NOT_JSON])
    detail = f"{type(error).__name__}: {error}"
    if isinstance(error, ContextOverflowError):
        return ProviderCallError(ErrorCode.CONTEXT_OVERFLOW, detail, may_pass=False)
    # A wrong key or an unknown model stays wrong; what the library does not know may pass.
    may_pass = error.is_retryable if isinstance(error, ModelError) else True
    return ProviderCallError(ErrorCode.PROVIDER_ERROR, detail, may_pass=may_pass)
