"""The configuration a run starts with: resolved field by field when the run starts, then frozen.

Each field takes the first value set in this order: the request that starts the run, the project,
the settings of the user, the server default. Models follow the same order with the settings of
the user per agent role in the place of the user level.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any

from khoailanggraph.domain.run_config import DEFAULT_MAX_STEPS
from khoailanggraph.features.runs import messages, service
from khoailanggraph.modules.accounts import accounts_facade
from khoailanggraph.modules.workflow import latest_definition
from khoailanggraph.platform.http.run_defaults import RunDefaultsSchema
from khoailanggraph.platform.json_bytes import read_object
from khoailanggraph.shared.types.errors import FieldProblem, field_invalid, fields_invalid

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.model_access import ModelRegistry
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.settings import RunSettings
    from khoailanggraph.shared.types.agent_role import AgentRole
    from khoailanggraph.shared.types.model_id import ModelId


def server_models() -> dict[AgentRole, ModelId]:
    """The model of each agent role the server picks when nothing else does: none, so that each
    role resolves through `config/models.yaml` when it calls a model."""
    return {}


def parameter_defaults() -> dict[str, Any]:
    """The default of each run parameter in the parameter schema of the workflow definition."""
    return latest_definition().run_defaults_rules.run_parameter_defaults()


def server_review_checkpoints(runs: RunSettings) -> list[str]:
    """The checkpoints a run pauses at when no level names any."""
    configured = runs.default_review_checkpoints
    return latest_definition().graph.checkpoint_names() if configured is None else list(configured)


def request_problems(
    run_config: RunDefaultsSchema | None,
    models: Mapping[AgentRole, ModelId] | None,
    registry: ModelRegistry,
) -> None:
    """Answer `422 validation_failed` for the settings in a message request that are not valid;
    the models are checked against the registry."""
    problems: list[FieldProblem] = []
    if run_config is not None:
        problems += latest_definition().run_defaults_rules.run_defaults_problems(
            "run_config", run_config.to_run_defaults()
        )
    if models is not None:
        problems += latest_definition().roles.model_problems("models", models, registry)
    if problems:
        raise fields_invalid(problems)


CHOICES_KEY = "choices"


@dataclass(frozen=True)
class RunChoices:
    """What the sender of a message chose for a run that the message may start."""

    run_config: RunDefaultsSchema | None = None
    models: dict[AgentRole, ModelId] | None = None


def choices_input(choices: RunChoices) -> dict[str, Any]:
    """What the sender chose for one run, kept in the input of the run: the resolved configuration
    cannot tell a choice from a saved setting, and a retry has to repeat the choices only."""
    chosen: dict[str, Any] = {}
    if choices.run_config is not None:
        chosen["run_config"] = choices.run_config.model_dump(mode="json", exclude_none=True)
    if choices.models:
        chosen["models"] = dict(choices.models)
    return {CHOICES_KEY: chosen} if chosen else {}


def choices_of(run_input: bytes | None) -> RunChoices:
    """The choices kept in the input of a run."""
    chosen = read_object(run_input).get(CHOICES_KEY) or {}
    config = chosen.get("run_config")
    return RunChoices(
        run_config=None if config is None else RunDefaultsSchema.model_validate(config),
        models=chosen.get("models"),
    )


async def resolve_run_config(
    session: AsyncSession,
    project: ProjectSnapshot,
    user_id: UUID,
    runs: RunSettings,
    choices: RunChoices,
) -> dict[str, Any]:
    """The frozen configuration of a run that starts now."""
    accounts = accounts_facade(session)
    run_defaults = asdict(await accounts.run_defaults(user_id))
    levels: list[dict[str, Any]] = [
        choices.run_config.model_dump(exclude_none=True) if choices.run_config is not None else {},
        asdict(project.run_defaults),
        run_defaults,
    ]

    def first(name: str, default: Any) -> Any:  # noqa: ANN401 - older than the rule
        for level in levels:
            if level.get(name) is not None:
                return level[name]
        return default

    parameters = parameter_defaults()
    for level in reversed(levels):
        parameters.update(level.get("parameters") or {})
    chosen = await accounts.chosen_models(user_id)
    resolved_models: dict[AgentRole, ModelId] = {
        **service.role_models(),
        **server_models(),
        **chosen,
        **project.model_overrides,
        **(choices.models or {}),
    }
    return {
        "models": resolved_models,
        "review_checkpoints": first("review_checkpoints", server_review_checkpoints(runs)),
        "output_language": project.output_language,
        "max_steps": first("max_steps", DEFAULT_MAX_STEPS),
        "max_cost_usd": first("max_cost_usd", None),
        "parameters": parameters,
    }


class RunPolicy:
    """Checks the budget of one user and settles the settings of their new runs."""

    def __init__(
        self,
        session: AsyncSession,
        user_id: UUID,
        settings: RunSettings,
        registry: ModelRegistry,
    ) -> None:
        self.user_id = user_id
        self._session = session
        self._settings = settings
        self._registry = registry

    async def check_message(self, content: str, choices: RunChoices) -> None:
        """Refuse a message that is empty, chooses what does not exist or has no budget left."""
        if not content.strip():
            raise field_invalid(field="content", message=messages.CONTENT_EMPTY)
        request_problems(choices.run_config, choices.models, self._registry)
        await self.ensure_budget()

    async def ensure_budget(self) -> None:
        """Raise `budget_exceeded` when the month of the user has no budget left."""
        await service.ensure_budget(self._session, self.user_id, self._settings)

    async def resolve_config(
        self, project: ProjectSnapshot, choices: RunChoices
    ) -> dict[str, object]:
        """The settings a run starts with, from the choices down to the defaults."""
        return await resolve_run_config(
            self._session, project, self.user_id, self._settings, choices
        )
