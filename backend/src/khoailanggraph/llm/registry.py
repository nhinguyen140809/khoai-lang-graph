"""Model profiles: the registry of `config/models.yaml` (README: Model
Configuration).

Agents ask for a role, never a model; this module turns a role into a
`provider:model` string by merging the file's defaults and role overrides. The
caller (the run executor) layers user and project settings on top before it
freezes the run config; this registry only reads the file.
"""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel, Field, PositiveFloat, model_validator
from yaml import safe_load

from khoailanggraph.shared.agents.tokens import TokenEstimator

if TYPE_CHECKING:
    from pathlib import Path

    from khoailanggraph.settings import LlmSettings


# Used when the models file does not state it: low enough for most texts in Vietnamese.
DEFAULT_CHARS_PER_TOKEN = 2.5

Capability = Literal["tool_calling", "structured_output", "streaming", "vision"]


class ModelFacts(BaseModel):
    """What the provider of a model publishes: its context window and its prices, in US dollars
    per million tokens. A price that is not published is None."""

    context_window: int
    input_price_per_mtok: float | None = None
    output_price_per_mtok: float | None = None
    cache_read_price_per_mtok: float | None = None
    cache_write_price_per_mtok: float | None = None


class PublishedPrices(BaseModel):
    """The parsed `config/model_prices.json`, which `scripts/sync_model_prices.py` writes."""

    source: str
    models: dict[str, ModelFacts]


class ModelProfile(ModelFacts):
    """One allowlist entry: what a user may pick, and what the model offers.

    `priced_as` names the model in the published prices, so an entry repeats neither its prices
    nor its context window; a value the entry states itself wins over the published one.

    `allowed_roles` names the agent roles the model may serve; left out, it serves every role
    (the catalog lists the roles of the workflow definition in use).

    `base_url` and `api_key_env` say where the model is served. A model with a `base_url` is
    called through the OpenAI-compatible protocol, whatever the name before the colon of its id
    (for example `gemini:gemini-2.5-flash`). `api_key_env` is the NAME of the variable that holds
    the key, read from the environment or `backend/.env`; a key never sits in this file. A model
    with neither uses the `OPENAI_BASE_URL` and `OPENAI_API_KEY` settings, as before.
    """

    id: str
    label: str
    priced_as: str | None = None
    base_url: str | None = None
    api_key_env: str | None = None
    capabilities: list[Capability] = Field(default_factory=list)
    allowed_roles: list[str] | None = None
    # The options of a call that make the model answer without its reasoning. Empty when it has none
    # or cannot leave it out.
    without_reasoning: dict[str, str] = Field(default_factory=dict)
    # The average length of a token of the model; left out, the default of the file counts.
    chars_per_token: PositiveFloat | None = None

    @model_validator(mode="after")
    def _endpoint_names_its_key(self) -> ModelProfile:
        """A model at its own address names the variable of its key: without one, the client
        library would send the key of `OPENAI_API_KEY` to an address that is not the gateway."""
        if self.base_url and not self.api_key_env:
            msg = f"Model '{self.id}' sets base_url, so it must set api_key_env as well."
            raise ValueError(msg)
        return self


class ModelCatalogEntry(BaseModel):
    """A model a user may pick (GET /models), as the API serves it."""

    model_id: str
    provider: str
    display_name: str
    capabilities: list[Capability]
    context_window: int
    input_price_per_mtok: float | None
    output_price_per_mtok: float | None
    cache_read_price_per_mtok: float | None
    cache_write_price_per_mtok: float | None
    allowed_roles: list[str]


class ModelRegistry(BaseModel):
    """The parsed `config/models.yaml`: defaults, per-role overrides, allowlist."""

    default_model: str
    default_temperature: float = 0.2
    max_retries: int = 2
    chars_per_token: PositiveFloat = DEFAULT_CHARS_PER_TOKEN
    roles: dict[str, str] = Field(default_factory=dict)
    allowlist: list[ModelProfile] = Field(default_factory=list)

    def catalog(self, roles: list[str]) -> list[ModelCatalogEntry]:
        """The models a user may pick, ordered by `model_id`; `roles` are the agent roles of the
        workflow definition in use, which a model without a list of its own serves."""
        return [
            ModelCatalogEntry(
                model_id=entry.id,
                provider=entry.id.partition(":")[0],
                display_name=entry.label,
                capabilities=entry.capabilities,
                context_window=entry.context_window,
                input_price_per_mtok=entry.input_price_per_mtok,
                output_price_per_mtok=entry.output_price_per_mtok,
                cache_read_price_per_mtok=entry.cache_read_price_per_mtok,
                cache_write_price_per_mtok=entry.cache_write_price_per_mtok,
                allowed_roles=roles if entry.allowed_roles is None else entry.allowed_roles,
            )
            for entry in sorted(self.allowlist, key=lambda profile: profile.id)
        ]

    def profile(self, model_id: str) -> ModelProfile | None:
        """The allowlist entry of a model id, None for a model that is not listed."""
        return next((entry for entry in self.allowlist if entry.id == model_id), None)

    def model_for_role(self, role: str) -> str:
        """The `provider:model` of a role; an unlisted role uses the default."""
        return self.roles.get(role, self.default_model)

    def token_estimator(self, model_id: str) -> TokenEstimator:
        """Estimates the tokens of a text for a model."""
        profile = self.profile(model_id)
        own = None if profile is None else profile.chars_per_token
        return TokenEstimator(own or self.chars_per_token)


def _profile_of(entry: dict[str, object], prices_file: Path) -> ModelProfile:
    """An allowlist entry, completed with the published facts of the model it is priced as."""
    priced_as = entry.get("priced_as")
    if priced_as is None:
        return ModelProfile.model_validate(entry)
    published = PublishedPrices.model_validate_json(prices_file.read_text(encoding="utf-8"))
    facts = published.models.get(str(priced_as))
    if facts is None:
        msg = (
            f"Model '{entry.get('id')}' is priced as '{priced_as}', which {prices_file} does not "
            "list; run scripts/sync_model_prices.py."
        )
        raise ValueError(msg)
    return ModelProfile.model_validate({**facts.model_dump(), **entry})


def load_registry(settings: LlmSettings) -> ModelRegistry:
    """The model profiles of the configured files, parsed once for each pair of files. A missing
    file, or a config that names no default model, is an error: no model is chosen in its place."""
    return _parsed(settings.models_config_file, settings.model_prices_file)


@lru_cache
def _parsed(path: Path, prices: Path) -> ModelRegistry:
    raw: dict[str, Any] = safe_load(path.read_text(encoding="utf-8")) or {}
    defaults = raw.get("defaults") or {}
    default_model = defaults.get("model")
    if not default_model:
        msg = f"The models config {path} names no default model (defaults.model)."
        raise ValueError(msg)
    allowlist = [_profile_of(entry, prices) for entry in raw.get("allowlist", [])]
    return ModelRegistry(
        default_model=str(default_model),
        default_temperature=float(defaults.get("temperature", 0.2)),
        max_retries=int(defaults.get("max_retries", 2)),
        chars_per_token=float(defaults.get("chars_per_token", DEFAULT_CHARS_PER_TOKEN)),
        roles={str(key): str(value) for key, value in (raw.get("roles") or {}).items()},
        allowlist=allowlist,
    )


class ModelAccess:
    """The settings of the models that the process was given."""

    def __init__(self) -> None:
        self._settings: LlmSettings | None = None

    def use(self, settings: LlmSettings) -> None:
        """Take these settings from now on."""
        self._settings = settings

    @property
    def registry(self) -> ModelRegistry:
        """The model profiles of the settings; an error when the process was not given any."""
        if self._settings is None:
            msg = "call configure_models before the first use of the model catalog"
            raise RuntimeError(msg)
        return load_registry(self._settings)


_access = ModelAccess()


def configure_models(settings: LlmSettings) -> None:
    """Serve the catalog of these settings. Every process does this once, when it starts."""
    _access.use(settings)


def default_registry() -> ModelRegistry:
    """The model profiles of the process, for the catalog that a user picks from."""
    return _access.registry
