"""The models called through the protocol of OpenAI, at OpenAI or at any address that serves it."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

from pydantic import SecretStr

from khoailanggraph.modules.model_access.domain.call_failures import EarlyFinish
from khoailanggraph.modules.model_access.infrastructure.providers.contract import ModelProvider
from khoailanggraph.shared.settings import env_value

if TYPE_CHECKING:
    from collections.abc import Mapping

    from langchain_core.language_models.chat_models import BaseChatModel

    from khoailanggraph.modules.model_access.domain.model_registry import ModelProfile
    from khoailanggraph.modules.model_access.infrastructure.llm_settings import LlmSettings
    from khoailanggraph.modules.model_access.infrastructure.providers.contract import ModelSpec


# The values of `finish_reason` for an answer that is not complete.
EARLY_FINISH_REASONS = {
    "content_filter": EarlyFinish.REFUSAL,
    "length": EarlyFinish.LENGTH,
}


class OpenAIModelProvider(ModelProvider):
    """Calls the chat completions API of OpenAI, or of a gateway or provider that copies it."""

    def chat_model(self, spec: ModelSpec) -> BaseChatModel:  # noqa: PLR6301 - the provider protocol calls it on an instance
        """The model at the address and with the key of its entry, else of the settings."""
        from langchain_openai import ChatOpenAI  # noqa: PLC0415 - loaded only when used

        settings = spec.settings
        # Transient gateway errors (5xx timeouts) retry with the openai
        # client; a long agent conversation tolerates the added latency.
        # Streaming keeps bytes flowing so the gateway's ~90s no-response
        # proxy ceiling never fires: a persona call generating 2-3k tokens
        # ran 305s streamed where every non-streamed attempt 504'd
        # (verified 2026-10-27 against the real gateway). The token cap
        # bounds a degenerate streamed generation (one looped to 386KB of
        # carriage returns) so the retry of the client takes over instead of a
        # runaway. The largest lawful output (the analyst's one-call batch:
        # RAW+AR+latent+assumptions+conflicts) truncated at 16k on the real
        # run of 2026-10-27 and at 32k, hidden reasoning included, on the
        # run of 2026-11-10, so the cap is the `llm_max_output_tokens` setting.
        return ChatOpenAI(
            model=spec.name,
            temperature=spec.temperature,
            max_retries=spec.max_retries,
            max_tokens=settings.llm_max_output_tokens,
            streaming=True,
            timeout=settings.llm_call_timeout.total_seconds(),
            **_credentials(spec.profile, settings),
        )

    @property
    def cache_mark(self) -> None:
        """OpenAI and the servers that copy its API cache every repeated start by themselves,
        and the OpenAI client refuses a `cache_control` field."""
        return None

    def early_finish_in(self, metadata: Mapping[str, object]) -> EarlyFinish | None:  # noqa: PLR6301 - the provider protocol calls it on an instance
        """What the `finish_reason` of the answer says."""
        return EARLY_FINISH_REASONS.get(str(metadata.get("finish_reason")))

    def early_finish_of(self, error: Exception) -> EarlyFinish | None:  # noqa: PLR6301 - the provider protocol calls it on an instance
        """The library raises an error when it cannot parse an answer that ended early."""
        from langchain_openai.chat_models.base import (  # noqa: PLC0415 - loaded only when used
            OpenAIRefusalError,
        )
        from openai import (  # noqa: PLC0415 - loaded only when used
            ContentFilterFinishReasonError,
            LengthFinishReasonError,
        )

        if isinstance(error, OpenAIRefusalError | ContentFilterFinishReasonError):
            return EarlyFinish.REFUSAL
        return EarlyFinish.LENGTH if isinstance(error, LengthFinishReasonError) else None


class _Credentials(TypedDict, total=False):
    """The endpoint and the key that a client of the OpenAI-compatible protocol is given."""

    api_key: SecretStr
    base_url: str


def _credentials(profile: ModelProfile | None, settings: LlmSettings) -> _Credentials:
    """The endpoint and key of a model called through the OpenAI-compatible protocol.

    A model of the allowlist with its own `base_url` or `api_key_env` uses them, and never the
    gateway of the settings, so one run can call several endpoints. Any other model uses the
    `OPENAI_BASE_URL` and `OPENAI_API_KEY` settings, and what is left out stays with the client
    library, which reads the process environment itself.
    """
    credentials: _Credentials = {}
    if profile is not None and profile.api_key_env:
        key = env_value(profile.api_key_env)
        if key is None:
            msg = (
                f"Model '{profile.id}' needs the variable {profile.api_key_env}, which is not set."
            )
            raise ValueError(msg)
        credentials["api_key"] = SecretStr(key)
    elif profile is None or not profile.base_url:
        if settings.openai_api_key:
            credentials["api_key"] = SecretStr(settings.openai_api_key)
    if profile is not None and profile.base_url:
        credentials["base_url"] = profile.base_url
    elif settings.openai_base_url:
        credentials["base_url"] = settings.openai_base_url
    return credentials
