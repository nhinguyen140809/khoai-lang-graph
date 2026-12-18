"""How the application reaches the language models."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003 - pydantic reads the annotation at run time

from khoailanggraph.settings.env import BACKEND_DIR, EnvSettings


class LlmSettings(EnvSettings):
    """The model profiles, the gateway and the limits of one call to a model."""

    # The model profiles file (defaults, role mapping, allowlist).
    models_config_file: Path = BACKEND_DIR / "config" / "models.yaml"
    # The OpenAI-compatible gateway the models are called through. None keeps what the process
    # environment provides, since the client reads OPENAI_API_KEY and OPENAI_BASE_URL itself.
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    # How long one call to a model may take before the client gives up (seconds).
    llm_call_timeout_seconds: float = 300.0
    # The most tokens one call to a model may generate, hidden reasoning included; a reply cut
    # at this length cannot be parsed, so the call is tried again.
    llm_max_output_tokens: int = 65536
