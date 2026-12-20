"""The endpoint and key of a model come from its allowlist entry, else from the settings."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from khoailanggraph.llm import factory
from khoailanggraph.llm import registry as registry_module
from khoailanggraph.llm.providers import AnthropicModelProvider, OpenAIModelProvider
from khoailanggraph.llm.registry import ModelProfile, ModelRegistry, load_registry
from khoailanggraph.settings import LlmSettings, env_value, get_settings

if TYPE_CHECKING:
    from pathlib import Path

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


def _profile(model_id: str, **fields: str) -> ModelProfile:
    return ModelProfile(id=model_id, label=model_id, context_window=1000, **fields)


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> ModelRegistry:
    """A registry with one model on its own endpoint and one on the gateway of the settings."""
    built = ModelRegistry(
        default_model="openai:gpt-4.1",
        allowlist=[
            _profile("gemini:gemini-2.5-flash", base_url=GEMINI_URL, api_key_env="TEST_GEMINI_KEY"),
            _profile("openai:gpt-4.1"),
        ],
    )
    monkeypatch.setattr(factory, "default_registry", lambda: built)
    settings = get_settings().llm
    monkeypatch.setattr(settings, "openai_base_url", "https://gateway.example/v1")
    monkeypatch.setattr(settings, "openai_api_key", "gateway-key")
    return built


def test_a_model_with_a_base_url_uses_its_own_endpoint_and_key(
    registry: ModelRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TEST_GEMINI_KEY", "gemini-key")

    model = factory.build_chat_model("gemini:gemini-2.5-flash")

    assert isinstance(model, ChatOpenAI)
    assert model.model_name == "gemini-2.5-flash"
    assert model.openai_api_base == GEMINI_URL
    assert isinstance(model.openai_api_key, SecretStr)
    assert model.openai_api_key.get_secret_value() == "gemini-key"


def test_a_model_without_its_own_endpoint_uses_the_settings(registry: ModelRegistry) -> None:
    model = factory.build_chat_model("openai:gpt-4.1")

    assert isinstance(model, ChatOpenAI)
    assert model.openai_api_base == "https://gateway.example/v1"
    assert isinstance(model.openai_api_key, SecretStr)
    assert model.openai_api_key.get_secret_value() == "gateway-key"


def test_a_missing_key_variable_is_named_in_the_error(
    registry: ModelRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TEST_GEMINI_KEY", raising=False)

    with pytest.raises(ValueError, match="TEST_GEMINI_KEY"):
        factory.build_chat_model("gemini:gemini-2.5-flash")


def test_an_unlisted_provider_without_a_base_url_is_refused(registry: ModelRegistry) -> None:
    with pytest.raises(ValueError, match="Unknown LLM provider"):
        factory.build_chat_model("mistral:large")


def test_the_models_are_reached_with_the_settings_given_at_the_start(tmp_path: Path) -> None:
    file = tmp_path / "models.yaml"
    file.write_text("defaults:\n  model: openai:from-this-file\n", encoding="utf-8")

    factory.configure_models(
        LlmSettings(models_config_file=file, openai_api_key="key", llm_max_output_tokens=123)
    )

    assert factory.resolve_model_id("analyst") == "openai:from-this-file"
    model = factory.build_chat_model("openai:any")
    assert isinstance(model, ChatOpenAI)
    assert model.max_tokens == 123


def test_a_process_that_was_not_configured_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(registry_module, "_access", registry_module.ModelAccess())

    with pytest.raises(RuntimeError, match="configure_models"):
        factory.resolve_model_id("analyst")


def test_the_name_in_the_id_chooses_the_provider(registry: ModelRegistry) -> None:
    assert isinstance(factory.provider_of("anthropic:claude"), AnthropicModelProvider)
    assert isinstance(factory.provider_of("openai:unlisted"), OpenAIModelProvider)
    assert isinstance(factory.provider_of("gemini:gemini-2.5-flash"), OpenAIModelProvider)


def test_a_base_url_without_a_key_variable_is_refused() -> None:
    with pytest.raises(ValueError, match="api_key_env"):
        _profile("local:qwen3", base_url="http://localhost:8000/v1")


def test_env_value_reads_the_environment_and_ignores_empty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TEST_ENV_VALUE", "set")
    monkeypatch.setenv("TEST_ENV_EMPTY", "")

    assert env_value("TEST_ENV_VALUE") == "set"
    assert env_value("TEST_ENV_EMPTY") is None
    assert env_value("TEST_ENV_NEVER_DEFINED_ANYWHERE") is None


def _config(tmp_path: Path, entry: str) -> LlmSettings:
    models, prices = tmp_path / "models.yaml", tmp_path / "prices.json"
    models.write_text(
        f"defaults: {{model: 'openai:m'}}\nallowlist:\n  - {{id: 'openai:m', label: M, {entry}}}\n",
        encoding="utf-8",
    )
    prices.write_text(
        '{"source": "s", "models": {"lab/m": {"context_window": 1000, "input_price_per_mtok": 2,'
        ' "output_price_per_mtok": 8}}}',
        encoding="utf-8",
    )
    return LlmSettings(models_config_file=models, model_prices_file=prices)


def test_a_model_takes_its_published_prices_and_keeps_what_its_entry_states(
    tmp_path: Path,
) -> None:
    settings = _config(tmp_path, "priced_as: lab/m, input_price_per_mtok: 1")

    profile = load_registry(settings).profile("openai:m")

    assert profile is not None
    assert profile.context_window == 1000
    assert profile.input_price_per_mtok == 1
    assert profile.output_price_per_mtok == 8


def test_a_model_priced_as_one_that_is_not_published_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="priced as 'lab/other'"):
        load_registry(_config(tmp_path, "priced_as: lab/other"))


def test_the_reasoning_is_turned_off_only_for_a_model_that_says_how(
    registry: ModelRegistry,
) -> None:
    registry.allowlist[1].without_reasoning = {"reasoning_effort": "none"}

    assert factory.options_without_reasoning("openai:gpt-4.1") == {"reasoning_effort": "none"}
    assert factory.options_without_reasoning("gemini:gemini-2.5-flash") == {}
    assert factory.options_without_reasoning("openai:unlisted") == {}
