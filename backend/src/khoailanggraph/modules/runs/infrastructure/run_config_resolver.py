"""The configuration of a run as the workflow defines it: resolved field by field when the run
starts, then frozen.

Each field takes the first value set in this order: the request that starts the run, the project,
the settings of the user, the server default. Models follow the same order with the settings of
the user per agent role in the place of the user level.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.application.run_config_resolution import (
    ChoiceRules,
    RunConfigResolver,
)
from khoailanggraph.modules.workflow import RunConfig, latest_definition
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.run_defaults import DEFAULT_MAX_STEPS, RunDefaults

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from khoailanggraph.modules.accounts import AccountsFacade
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.runs.application.run_config_resolution import RoleModelProblems
    from khoailanggraph.modules.runs.domain.run_choices import RunChoices
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.types.errors import FieldProblem
    from khoailanggraph.shared.types.model_id import ModelId
    from khoailanggraph.shared.types.user_id import UserId


@dataclass(frozen=True)
class ServerRunDefaults:
    """What the server sets for a run when no level sets it."""

    # The checkpoints a run pauses at; None means every checkpoint of the workflow.
    review_checkpoints: Sequence[str] | None
    # The model of each agent role, read when a run starts.
    role_models: Callable[[], Mapping[AgentRole, ModelId]]

    def checkpoints(self) -> list[NodeId]:
        """The checkpoints a run pauses at when no level names any."""
        if self.review_checkpoints is None:
            return latest_definition().graph.checkpoint_names()
        return [NodeId(checkpoint) for checkpoint in self.review_checkpoints]


class SettingsRunConfigResolver(RunConfigResolver):
    """Resolves the frozen configuration of the runs of a user."""

    def __init__(self, accounts: AccountsFacade, defaults: ServerRunDefaults) -> None:
        self._accounts = accounts
        self._defaults = defaults

    async def resolved_json(
        self, project: ProjectSnapshot, user_id: UserId, choices: RunChoices
    ) -> dict[str, object]:
        """The configuration of a run that starts now, as JSON."""
        return (await self.resolve(project, user_id, choices)).model_dump(mode="json")

    async def resolve(
        self, project: ProjectSnapshot, user_id: UserId, choices: RunChoices
    ) -> RunConfig:
        """The configuration of a run that starts now: each setting from the choices of the run,
        else from the project, else from the user, else its default."""
        levels = [
            choices.run_defaults if choices.run_defaults is not None else RunDefaults(),
            project.run_defaults,
            await self._accounts.run_defaults(user_id),
        ]

        def first[T](setting: Callable[[RunDefaults], T | None], default: T) -> T:
            return next(
                (value for level in levels if (value := setting(level)) is not None), default
            )

        parameters = latest_definition().run_defaults_rules.run_parameter_defaults()
        for level in reversed(levels):
            parameters.update(level.parameters or {})
        resolved_models: dict[AgentRole, ModelId] = {
            **self._defaults.role_models(),
            **await self._accounts.chosen_models(user_id),
            **project.model_overrides,
            **(choices.models or {}),
        }
        return RunConfig.model_validate(
            {
                "models": resolved_models,
                "review_checkpoints": first(
                    lambda level: level.review_checkpoints,
                    [str(node) for node in self._defaults.checkpoints()],
                ),
                "output_language": project.output_language,
                "max_steps": first(lambda level: level.max_steps, DEFAULT_MAX_STEPS),
                "max_cost_usd": first(lambda level: level.max_cost_usd, None),
                "parameters": parameters,
            }
        )


class WorkflowChoiceRules(ChoiceRules):
    """The settings that a message may choose, checked by the rules of the workflow definition."""

    def problems(  # noqa: PLR6301 - the shape of the port
        self, choices: RunChoices, role_model_problems: RoleModelProblems
    ) -> list[FieldProblem]:
        """What is not valid in the settings and the models that the message chooses."""
        found: list[FieldProblem] = []
        if choices.run_defaults is not None:
            found += latest_definition().run_defaults_rules.run_defaults_problems(
                "run_config", choices.run_defaults
            )
        if choices.models is not None:
            found += latest_definition().roles.model_problems(
                "models", choices.models, role_model_problems
            )
        return found
