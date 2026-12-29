"""The models that may be chosen, what is known of each, and the model of each agent role.

Agents ask for a role, never a model: the registry turns a role into a `provider:model` id from the
defaults and the role overrides of the models file. The caller (the run executor) puts the choices
of the user and the project on top before it freezes the config of a run.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from khoailanggraph.modules.model_access.domain import messages
from khoailanggraph.shared.agents.tokens import TokenEstimator

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.types.model_capability import ModelCapability
    from khoailanggraph.shared.types.model_id import ModelId

# Used when the models file does not state it: low enough for most texts in Vietnamese.
DEFAULT_CHARS_PER_TOKEN = 2.5
# The temperature and the attempts of the library of a provider, when the models file states none.
DEFAULT_TEMPERATURE = 0.2
DEFAULT_MAX_RETRIES = 2


@dataclass(frozen=True, kw_only=True)
class ModelFacts:
    """What the provider of a model publishes: its context window and its prices, in US dollars
    per million tokens. A price that is not published is None."""

    context_window: int
    input_price_per_mtok: float | None = None
    output_price_per_mtok: float | None = None
    cache_read_price_per_mtok: float | None = None
    cache_write_price_per_mtok: float | None = None


@dataclass(frozen=True, kw_only=True)
class ModelProfile(ModelFacts):
    """One allowlist entry: what a user may pick, and what the model offers.

    `priced_as` names the model in the published prices, so an entry repeats neither its prices
    nor its context window; a value the entry states itself wins over the published one.

    `allowed_roles` names the agent roles the model is allowed for; None allows it for every role.

    `base_url` and `api_key_env` say where the model is served. A model with a `base_url` is
    called through the OpenAI-compatible protocol, whatever the name before the colon of its id
    (for example `gemini:gemini-2.5-flash`). `api_key_env` is the NAME of the variable that holds
    the key, read from the environment or `backend/.env`; a key never sits in the models file. A
    model with neither uses the `OPENAI_BASE_URL` and `OPENAI_API_KEY` settings.
    """

    id: ModelId
    label: str
    priced_as: ModelId | None = None
    base_url: str | None = None
    api_key_env: str | None = None
    capabilities: tuple[ModelCapability, ...] = ()
    allowed_roles: tuple[AgentRole, ...] | None = None
    # The options of a call that make the model answer without its reasoning. Empty when it has none
    # or cannot leave it out.
    without_reasoning: Mapping[str, str] = field(default_factory=dict)
    # The average length of a token of the model; None leaves the default of the registry.
    chars_per_token: float | None = None
    # False for a model whose provider refuses a temperature or asks to leave it out: its calls
    # send none, and the model samples as its provider decides.
    accepts_temperature: bool = True

    def __post_init__(self) -> None:
        """A model at its own address names the variable of its key: without one, the client
        library would send the key of `OPENAI_API_KEY` to an address that is not the gateway."""
        if self.base_url and not self.api_key_env:
            msg = f"Model '{self.id}' sets base_url, so it must set api_key_env as well."
            raise ValueError(msg)

    def allows_role(self, role: AgentRole) -> bool:
        """Whether the model is allowed for an agent role: for any role, when it names none."""
        return self.allowed_roles is None or role in self.allowed_roles


@dataclass(frozen=True, kw_only=True)
class ModelRegistry:
    """The defaults, the model of each agent role and the allowlist of the models file."""

    default_model: ModelId
    default_temperature: float = DEFAULT_TEMPERATURE
    max_retries: int = DEFAULT_MAX_RETRIES
    chars_per_token: float = DEFAULT_CHARS_PER_TOKEN
    roles: Mapping[AgentRole, ModelId] = field(default_factory=dict)
    allowlist: tuple[ModelProfile, ...] = ()

    def profile(self, model_id: ModelId) -> ModelProfile | None:
        """The allowlist entry of a model id, None for a model that is not listed."""
        return next((entry for entry in self.allowlist if entry.id == model_id), None)

    def role_model_problems(self, role: AgentRole, model_id: ModelId) -> list[str]:
        """Why the model may not be chosen for the agent role: it is not listed, or it is not
        allowed for that role. Empty when it may."""
        profile = self.profile(model_id)
        if profile is None:
            return [messages.NOT_A_MODEL]
        if not profile.allows_role(role):
            return [messages.ROLE_NOT_ALLOWED_FOR_MODEL]
        return []

    def model_for_role(self, role: AgentRole) -> ModelId:
        """The `provider:model` of a role; an unlisted role uses the default."""
        return self.roles.get(role, self.default_model)

    def token_estimator(self, model_id: ModelId) -> TokenEstimator:
        """Estimates the tokens of a text for a model."""
        profile = self.profile(model_id)
        own = None if profile is None else profile.chars_per_token
        return TokenEstimator(own or self.chars_per_token)
