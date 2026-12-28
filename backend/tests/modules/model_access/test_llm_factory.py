"""The endpoint and key of a model come from its allowlist entry, else from the settings."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, SecretStr

from khoailanggraph.composition.settings import get_settings
from khoailanggraph.modules.model_access import ModelProfile, ModelRegistry
from khoailanggraph.modules.model_access.adapters import LlmSettings, load_registry, model_clients
from khoailanggraph.modules.model_access.application.client import CheckedModelClient
from khoailanggraph.modules.model_access.infrastructure.factory import ModelFactory, ServedModel
from khoailanggraph.modules.model_access.infrastructure.langchain_chat_model import (
    LangChainChatModel,
)
from khoailanggraph.modules.model_access.infrastructure.providers import (
    AnthropicModelProvider,
    OpenAIModelProvider,
)
from khoailanggraph.shared.agents.chat_messages import UserMessage
from khoailanggraph.shared.agents.model_client import ReasoningMode
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.settings import env_value
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from pathlib import Path

    from langchain_core.language_models.chat_models import BaseChatModel

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


def _profile(
    model_id: str, *, base_url: str | None = None, api_key_env: str | None = None
) -> ModelProfile:
    return ModelProfile(
        id=ModelId(model_id),
        label=model_id,
        context_window=1000,
        base_url=base_url,
        api_key_env=api_key_env,
    )


LISTED = ModelRegistry(
    default_model=ModelId("openai:gpt-4.1"),
    allowlist=(
        _profile("gemini:gemini-2.5-flash", base_url=GEMINI_URL, api_key_env="TEST_GEMINI_KEY"),
        _profile("openai:gpt-4.1"),
    ),
)


def _served(model_id: str) -> ServedModel:
    """A model of a registry with one model on its own endpoint and one on the gateway of the
    settings."""
    settings = LlmSettings(openai_base_url="https://gateway.example/v1", openai_api_key="gw-key")
    return ModelFactory(LISTED, settings).of_model(ModelId(model_id))


def _key_of(model: ChatOpenAI) -> str:
    assert isinstance(model.openai_api_key, SecretStr)
    return model.openai_api_key.get_secret_value()


def test_a_model_with_a_base_url_uses_its_own_endpoint_and_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_GEMINI_KEY", "gemini-key")

    model = _served("gemini:gemini-2.5-flash").chat

    assert isinstance(model, ChatOpenAI)
    assert model.model_name == "gemini-2.5-flash"
    assert model.openai_api_base == GEMINI_URL
    assert _key_of(model) == "gemini-key"


def test_a_model_without_its_own_endpoint_uses_the_settings() -> None:
    model = _served("openai:gpt-4.1").chat

    assert isinstance(model, ChatOpenAI)
    assert model.openai_api_base == "https://gateway.example/v1"
    assert _key_of(model) == "gw-key"


def test_a_missing_key_variable_is_named_in_the_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_GEMINI_KEY", raising=False)

    with pytest.raises(ValueError, match="TEST_GEMINI_KEY"):
        _served("gemini:gemini-2.5-flash")


def test_an_unlisted_provider_without_a_base_url_is_refused() -> None:
    with pytest.raises(ValueError, match="Unknown LLM provider"):
        _served("mistral:large")


def test_a_role_gets_the_model_of_the_run_else_the_one_of_the_models_file(tmp_path: Path) -> None:
    file = tmp_path / "models.yaml"
    file.write_text("defaults:\n  model: openai:from-this-file\n", encoding="utf-8")
    settings = LlmSettings(models_config_file=file, openai_api_key="key", llm_max_output_tokens=123)
    clients = model_clients(load_registry(settings), settings)

    assert clients.of_role(AgentRole("analyst")).model_id == "openai:from-this-file"
    assert (
        clients.of_role(
            AgentRole("analyst"), {AgentRole("analyst"): ModelId("openai:chosen")}
        ).model_id
        == "openai:chosen"
    )


def test_the_default_model_of_the_settings_wins_over_the_one_of_the_models_file(
    tmp_path: Path,
) -> None:
    file = tmp_path / "models.yaml"
    file.write_text("defaults:\n  model: openai:from-this-file\n", encoding="utf-8")

    chosen = load_registry(
        LlmSettings(models_config_file=file, default_model=ModelId("anthropic:from-settings"))
    )
    kept = load_registry(LlmSettings(models_config_file=file, default_model=ModelId("")))

    assert (chosen.default_model, kept.default_model) == (
        "anthropic:from-settings",
        "openai:from-this-file",
    )


def test_a_model_that_takes_no_temperature_is_built_without_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    plain = ModelProfile(id=ModelId("anthropic:plain"), label="plain", context_window=1000)
    fixed = ModelProfile(
        id=ModelId("anthropic:fixed"), label="fixed", context_window=1000, accepts_temperature=False
    )
    registry = ModelRegistry(default_model=plain.id, allowlist=(plain, fixed))
    factory = ModelFactory(registry, LlmSettings(llm_max_output_tokens=123))

    plain_model = factory.of_model(plain.id, 0.2).chat
    fixed_model = factory.of_model(fixed.id, 0.2).chat

    assert isinstance(plain_model, ChatAnthropic)
    assert isinstance(fixed_model, ChatAnthropic)
    assert (plain_model.temperature, fixed_model.temperature) == (0.2, None)
    assert (fixed_model.max_tokens, fixed_model.streaming) == (123, True)


def test_a_model_is_built_with_the_settings_of_its_factory() -> None:
    settings = LlmSettings(openai_api_key="key", llm_max_output_tokens=123)

    model = ModelFactory(LISTED, settings).of_model(ModelId("openai:any")).chat

    assert isinstance(model, ChatOpenAI)
    assert model.max_tokens == 123


def test_a_factory_builds_a_model_once_and_shares_it_with_no_other() -> None:
    settings = LlmSettings(openai_api_key="key")
    factory = ModelFactory(LISTED, settings)

    first = factory.of_model(ModelId("openai:any"))

    assert factory.of_model(ModelId("openai:any")) is first
    assert ModelFactory(LISTED, settings).of_model(ModelId("openai:any")) is not first


def test_the_name_in_the_id_chooses_the_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_GEMINI_KEY", "gemini-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    factory = ModelFactory(LISTED, LlmSettings(openai_api_key="key"))

    assert isinstance(
        factory.of_model(ModelId("anthropic:claude")).provider, AnthropicModelProvider
    )
    assert isinstance(factory.of_model(ModelId("openai:unlisted")).provider, OpenAIModelProvider)
    assert isinstance(
        factory.of_model(ModelId("gemini:gemini-2.5-flash")).provider, OpenAIModelProvider
    )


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

    profile = load_registry(settings).profile(ModelId("openai:m"))

    assert profile is not None
    assert profile.context_window == 1000
    assert profile.input_price_per_mtok == 1
    assert profile.output_price_per_mtok == 8


def test_a_model_priced_as_one_that_is_not_published_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="priced as 'lab/other'"):
        load_registry(_config(tmp_path, "priced_as: lab/other"))


@pytest.mark.parametrize(
    ("profile", "options"),
    [
        (
            ModelProfile(
                id=ModelId("openai:m"),
                label="m",
                context_window=1000,
                without_reasoning={"reasoning_effort": "none"},
            ),
            {"reasoning_effort": "none"},
        ),
        (_profile("openai:m"), {}),
        (None, {}),
    ],
    ids=["a model that says how", "a model that does not", "a model that is not listed"],
)
def test_the_reasoning_is_turned_off_only_for_a_model_that_says_how(
    profile: ModelProfile | None, options: dict[str, str]
) -> None:
    chat = _OptionsKept()
    served = ServedModel(
        ModelId("openai:m"), cast("BaseChatModel", chat), OpenAIModelProvider(), profile
    )
    client = CheckedModelClient(LangChainChatModel(served), None, max_attempts=1)

    client.turn([UserMessage("Grade.")], [_Grade], ReasoningMode.OFF)
    without = chat.options
    client.turn([UserMessage("Grade.")], [_Grade])

    assert (without, chat.options) == (options, {})


class _Grade(BaseModel):
    """A tool that the model may call."""

    grade: int


class _OptionsKept:
    """A chat model that keeps the options that its tools were bound with, and answers at once."""

    def __init__(self) -> None:
        self.options: dict[str, object] = {}

    def bind_tools(self, _tools: object, **options: object) -> _OptionsKept:
        self.options = options
        return self

    def invoke(self, _messages: object, config: object = None) -> AIMessage:
        del config
        return AIMessage("Done.")


def test_a_model_estimates_tokens_with_its_own_number_or_the_default() -> None:
    profile = ModelProfile(id=ModelId("a:own"), label="own", context_window=1000, chars_per_token=2)
    built = ModelRegistry(default_model=ModelId("a:own"), chars_per_token=4, allowlist=(profile,))

    assert built.token_estimator(ModelId("a:own")).chars_per_token == 2
    assert built.token_estimator(ModelId("a:not-listed")).chars_per_token == 4


def test_the_models_file_states_the_length_of_a_token() -> None:
    assert load_registry(get_settings().llm).chars_per_token == 2.5
