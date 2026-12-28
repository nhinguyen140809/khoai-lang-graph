"""How the application reaches the language models."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from pydantic import PositiveInt

from khoailanggraph.shared.quantities.duration import Duration
from khoailanggraph.shared.settings.config_file import InFile
from khoailanggraph.shared.settings.env import BACKEND_DIR, EnvSettings
from khoailanggraph.shared.types.model_id import ModelId


class LlmSettings(EnvSettings):
    """The model profiles, the gateway and the limits of one call to a model."""

    # The model profiles file (defaults, role mapping, allowlist).
    models_config_file: Path = BACKEND_DIR / "config" / "models.yaml"
    # The model of a role that the models file maps to no other one, in place of `defaults.model`
    # of that file; None or an empty value keeps the one of the file.
    default_model: ModelId | None = None
    # The published prices and context windows that the profiles refer to.
    model_prices_file: Path = BACKEND_DIR / "config" / "model_prices.json"
    # The OpenAI-compatible gateway the models are called through. None keeps what the process
    # environment provides, since the client reads OPENAI_API_KEY and OPENAI_BASE_URL itself.
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    # The key of Anthropic, from ANTHROPIC_API_KEY of the environment or the .env file: the client
    # library would read only the environment.
    anthropic_api_key: str | None = None
    # How long one call to a model may take before the client gives up.
    llm_call_timeout: Annotated[Duration, InFile("llm.call_timeout")]
    # The most tokens one call to a model may generate, hidden reasoning included; a reply cut
    # at this length cannot be parsed, so the call is tried again.
    llm_max_output_tokens: Annotated[int, InFile("llm.max_output_tokens")]
    # How many calls one answer may take: the first one, and those that correct it.
    llm_answer_max_attempts: Annotated[PositiveInt, InFile("llm.answer_max_attempts")]
