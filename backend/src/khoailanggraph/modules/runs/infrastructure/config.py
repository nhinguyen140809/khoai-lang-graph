"""The choices of the sender of a message as the input of a run keeps them, and the resolution of
the configuration of a run and the policy of the runs of a user, built over a session."""

from __future__ import annotations

from dataclasses import asdict, replace
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from khoailanggraph.modules.accounts.adapters import accounts_facade
from khoailanggraph.modules.runs.application.run_config_resolution import RunPolicy
from khoailanggraph.modules.runs.domain.run_choices import RunChoices
from khoailanggraph.modules.runs.infrastructure import service
from khoailanggraph.modules.runs.infrastructure.run_config_resolver import (
    ServerRunDefaults,
    SettingsRunConfigResolver,
    WorkflowChoiceRules,
)
from khoailanggraph.shared.database.json_bytes import read_object
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.run_defaults_schema import RunDefaultsSchema
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.model_access import ModelRegistry
    from khoailanggraph.modules.runs.application.ports import MonthlyBudget
    from khoailanggraph.modules.runs.domain.run import NewRun
    from khoailanggraph.modules.runs.infrastructure.run_settings import RunSettings
    from khoailanggraph.shared.types.user_id import UserId


def run_config_resolver(session: AsyncSession, runs: RunSettings) -> SettingsRunConfigResolver:
    """The resolution of the configuration of runs, reading the settings of the users through
    `session` and the defaults of the server from `runs`."""
    defaults = ServerRunDefaults(
        review_checkpoints=runs.default_review_checkpoints,
        role_models=service.run_role_models,
    )
    return SettingsRunConfigResolver(accounts_facade(session), defaults)


def run_policy(
    session: AsyncSession,
    user_id: UserId,
    runs: RunSettings,
    registry: ModelRegistry,
    budget: MonthlyBudget,
) -> RunPolicy:
    """The policy of the runs of a user, over `session`, the run settings, the models that the app
    serves and the budget of their month."""
    return RunPolicy(
        user_id,
        run_config_resolver(session, runs),
        WorkflowChoiceRules(),
        registry.role_model_problems,
        budget,
    )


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
