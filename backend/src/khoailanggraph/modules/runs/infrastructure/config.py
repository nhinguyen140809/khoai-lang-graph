"""The configuration a run starts with: resolved field by field when the run starts, then frozen.

Each field takes the first value set in this order: the request that starts the run, the project,
the settings of the user, the server default. Models follow the same order with the settings of
the user per agent role in the place of the user level.
"""

from __future__ import annotations

from dataclasses import asdict, replace
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from khoailanggraph.modules.accounts.adapters import accounts_facade
from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.modules.runs.domain.run_choices import RunChoices
from khoailanggraph.modules.runs.infrastructure import service
from khoailanggraph.modules.workflow import DEFAULT_MAX_STEPS, NodeId, RunConfig, latest_definition
from khoailanggraph.shared.database.json_bytes import read_object
from khoailanggraph.shared.http.run_defaults import RunDefaultsSchema
from khoailanggraph.shared.types.agent_role import AgentRole
from khoailanggraph.shared.types.errors import FieldProblem, field_invalid, fields_invalid
from khoailanggraph.shared.types.model_id import ModelId
from khoailanggraph.shared.types.run_defaults import RunDefaults

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.model_access import ModelRegistry
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.runs.domain.run import NewRun
    from khoailanggraph.modules.runs.infrastructure.run_settings import RunSettings
    from khoailanggraph.modules.usage import BudgetCheck
    from khoailanggraph.shared.types.aggregate_ids import UserId


def server_models() -> dict[AgentRole, ModelId]:
    """The model of each agent role the server picks when nothing else does: none, so that each
    role resolves through `config/models.yaml` when it calls a model."""
    return {}


def parameter_defaults() -> dict[str, object]:
    """The default of each run parameter in the parameter schema of the workflow definition."""
    return latest_definition().run_defaults_rules.run_parameter_defaults()


def server_review_checkpoints(runs: RunSettings) -> list[NodeId]:
    """The checkpoints a run pauses at when no level names any."""
    configured = runs.default_review_checkpoints
    if configured is None:
        return latest_definition().graph.checkpoint_names()
    return [NodeId(checkpoint) for checkpoint in configured]


def request_problems(
    run_defaults: RunDefaults | None,
    models: Mapping[AgentRole, ModelId] | None,
    registry: ModelRegistry,
) -> None:
    """Answer `422 validation_failed` for the settings in a message request that are not valid;
    the models are checked against the registry."""
    problems: list[FieldProblem] = []
    if run_defaults is not None:
        problems += latest_definition().run_defaults_rules.run_defaults_problems(
            "run_config", run_defaults
        )
    if models is not None:
        problems += latest_definition().roles.model_problems(
            "models", models, registry.role_model_problems
        )
    if problems:
        raise fields_invalid(problems)


class StoredChoices(BaseModel):
    """The choices of the sender as the input of a run keeps them."""

    model_config = ConfigDict(frozen=True)

    run_config: RunDefaultsSchema | None = None
    models: dict[AgentRole, ModelId] | None = None

    @classmethod
    def of(cls, choices: RunChoices) -> StoredChoices:
        """The stored form of the choices."""
        defaults = choices.run_defaults
        return cls(
            run_config=None if defaults is None else RunDefaultsSchema(**asdict(defaults)),
            models=None if choices.models is None else dict(choices.models),
        )

    def choices(self) -> RunChoices:
        """The choices that the stored form keeps."""
        run_config = self.run_config
        return RunChoices(
            run_defaults=None if run_config is None else run_config.to_run_defaults(),
            models=self.models,
        )


class RunInput(BaseModel):
    """The input that a run keeps: the step a retry starts from, and what the sender chose. The
    resolved configuration cannot tell a choice from a saved setting, and a retry has to repeat
    the choices only."""

    model_config = ConfigDict(frozen=True)

    retry_from_step_id: UUID | None = None
    choices: StoredChoices | None = None

    def stored(self) -> dict[str, object]:
        """The input as the run keeps it, without the parts that are not set."""
        return self.model_dump(mode="json", exclude_none=True)


def _kept_choices(choices: RunChoices) -> StoredChoices | None:
    """The choices as an input keeps them: none when the sender chose nothing."""
    if choices.is_empty():
        return None
    return StoredChoices.of(replace(choices, models=choices.models or None))


def choices_input(choices: RunChoices) -> dict[str, object]:
    """The input of a run that keeps only what the sender chose."""
    return RunInput(choices=_kept_choices(choices)).stored()


def run_input_of(new_run: NewRun) -> dict[str, object]:
    """The input that a new run keeps: the step a retry starts from and the choices of the
    sender."""
    return RunInput(
        retry_from_step_id=new_run.retry_from_step_id, choices=_kept_choices(new_run.choices)
    ).stored()


def retry_from_step_of(run_input: bytes | None) -> UUID | None:
    """The step that a retry starts from, kept in the input of the run; None for a run that is not
    a retry."""
    return RunInput.model_validate(read_object(run_input)).retry_from_step_id


def choices_of(run_input: bytes | None) -> RunChoices:
    """The choices kept in the input of a run, as the run keeps it."""
    return choices_from_input(read_object(run_input))


def choices_from_input(run_input: Mapping[str, object]) -> RunChoices:
    """The choices kept in the input of a run."""
    stored = RunInput.model_validate(run_input).choices
    return RunChoices() if stored is None else stored.choices()


async def resolve_run_config(
    session: AsyncSession,
    project: ProjectSnapshot,
    user_id: UserId,
    runs: RunSettings,
    choices: RunChoices,
) -> RunConfig:
    """The frozen configuration of a run that starts now: each setting from the choices of the
    run, else from the project, else from the user, else its default."""
    accounts = accounts_facade(session)
    levels = [
        choices.run_defaults if choices.run_defaults is not None else RunDefaults(),
        project.run_defaults,
        await accounts.run_defaults(user_id),
    ]

    def first[T](setting: Callable[[RunDefaults], T | None], default: T) -> T:
        return next((value for level in levels if (value := setting(level)) is not None), default)

    parameters = parameter_defaults()
    for level in reversed(levels):
        parameters.update(level.parameters or {})
    chosen = await accounts.chosen_models(user_id)
    resolved_models: dict[AgentRole, ModelId] = {
        **service.role_models(),
        **server_models(),
        **chosen,
        **project.model_overrides,
        **(choices.models or {}),
    }
    return RunConfig.model_validate(
        {
            "models": resolved_models,
            "review_checkpoints": first(
                lambda level: level.review_checkpoints,
                [str(node) for node in server_review_checkpoints(runs)],
            ),
            "output_language": project.output_language,
            "max_steps": first(lambda level: level.max_steps, DEFAULT_MAX_STEPS),
            "max_cost_usd": first(lambda level: level.max_cost_usd, None),
            "parameters": parameters,
        }
    )


class RunPolicy:
    """Checks the budget of one user and settles the settings of their new runs."""

    def __init__(
        self,
        session: AsyncSession,
        user_id: UserId,
        settings: RunSettings,
        registry: ModelRegistry,
        budget: BudgetCheck,
    ) -> None:
        self.user_id = user_id
        self._session = session
        self._settings = settings
        self._registry = registry
        self._budget = budget

    async def check_message(self, content: str, choices: RunChoices) -> None:
        """Refuse a message that is empty, chooses what does not exist or has no budget left."""
        if not content.strip():
            raise field_invalid(field="content", message=messages.CONTENT_EMPTY)
        request_problems(choices.run_defaults, choices.models, self._registry)
        await self.ensure_budget()

    async def ensure_budget(self) -> None:
        """Raise `budget_exceeded` when the month of the user has no budget left."""
        await self._budget.ensure_left(self.user_id)

    async def resolve_config(
        self, project: ProjectSnapshot, choices: RunChoices
    ) -> dict[str, object]:
        """The settings a run starts with, from the choices down to the defaults, as JSON."""
        resolved = await resolve_run_config(
            self._session, project, self.user_id, self._settings, choices
        )
        return resolved.model_dump(mode="json")
