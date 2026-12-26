"""The configuration a run starts with: resolved field by field when the run starts, then frozen,
and the checks of the settings that a message chooses for the run it may start.

Each field takes the first value set in this order: the request that starts the run, the project,
the settings of the user, the server default. Models follow the same order with the settings of
the user per agent role in the place of the user level.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.modules.workflow import DEFAULT_MAX_STEPS, NodeId, RunConfig, latest_definition
from khoailanggraph.shared.types.errors import FieldProblem, field_invalid, fields_invalid
from khoailanggraph.shared.types.run_defaults import RunDefaults

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from khoailanggraph.modules.accounts import AccountsFacade
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.runs.application.ports import MonthlyBudget
    from khoailanggraph.modules.runs.domain.run_choices import RunChoices
    from khoailanggraph.shared.types.agent_role import AgentRole
    from khoailanggraph.shared.types.aggregate_ids import UserId
    from khoailanggraph.shared.types.model_id import ModelId

# Why a model may not serve an agent role; empty when it may.
type RoleModelProblems = Callable[[AgentRole, ModelId], list[str]]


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


class RunConfigResolver:
    """Resolves the frozen configuration of the runs of a user."""

    def __init__(self, accounts: AccountsFacade, defaults: ServerRunDefaults) -> None:
        self._accounts = accounts
        self._defaults = defaults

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


class RunPolicy:
    """Checks the budget of one user and settles the settings of their new runs."""

    def __init__(
        self,
        user_id: UserId,
        resolver: RunConfigResolver,
        role_model_problems: RoleModelProblems,
        budget: MonthlyBudget,
    ) -> None:
        self.user_id = user_id
        self._resolver = resolver
        self._role_model_problems = role_model_problems
        self._budget = budget

    async def check_message(self, content: str, choices: RunChoices) -> None:
        """Refuse a message that is empty, chooses what does not exist or has no budget left."""
        if not content.strip():
            raise field_invalid(field="content", message=messages.CONTENT_EMPTY)
        _refuse_problems(choices, self._role_model_problems)
        await self.ensure_budget()

    async def ensure_budget(self) -> None:
        """Raise `budget_exceeded` when the month of the user has no budget left."""
        await self._budget.ensure_left(self.user_id)

    async def resolve_config(
        self, project: ProjectSnapshot, choices: RunChoices
    ) -> dict[str, object]:
        """The settings a run starts with, from the choices down to the defaults, as JSON."""
        resolved = await self._resolver.resolve(project, self.user_id, choices)
        return resolved.model_dump(mode="json")


def _refuse_problems(choices: RunChoices, role_model_problems: RoleModelProblems) -> None:
    """Answer `422 validation_failed` for the settings that a message chooses and that are not
    valid; the models are checked against the models that the app serves."""
    problems: list[FieldProblem] = []
    if choices.run_defaults is not None:
        problems += latest_definition().run_defaults_rules.run_defaults_problems(
            "run_config", choices.run_defaults
        )
    if choices.models is not None:
        problems += latest_definition().roles.model_problems(
            "models", choices.models, role_model_problems
        )
    if problems:
        raise fields_invalid(problems)
