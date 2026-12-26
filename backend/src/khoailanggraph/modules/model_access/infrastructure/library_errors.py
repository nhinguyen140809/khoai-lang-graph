"""The errors of the libraries of the models, as the failures of a call.

Only the errors that every library shares are read here; what is special about a provider comes from
its adapter.
"""

from __future__ import annotations

from json import JSONDecodeError
from typing import TYPE_CHECKING

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.exceptions import ContextOverflowError, ModelError, OutputParserException
from pydantic import ValidationError

from khoailanggraph.modules.model_access.domain.call_failures import (
    ProviderCallError,
    early_finish_failure,
)
from khoailanggraph.shared.agents.validation_issues import InvalidOutputError, issues_of
from khoailanggraph.shared.types.errors import ErrorCode
from khoailanggraph.shared.types.validation_issue import ValidationIssue

if TYPE_CHECKING:
    from langchain_core.outputs import LLMResult

    from khoailanggraph.modules.model_access.domain.call_failures import CallFailure, EarlyFinish
    from khoailanggraph.modules.model_access.infrastructure.providers import ModelProvider

NOT_JSON = ValidationIssue("The answer is not valid JSON")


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
