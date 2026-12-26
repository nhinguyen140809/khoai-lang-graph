"""The policy of the runs of a user: the checks of the settings that a message chooses for the run
it may start, and the configuration that the run starts with."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.shared.types.errors import FieldProblem, field_invalid, fields_invalid

if TYPE_CHECKING:
    from collections.abc import Callable

    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.runs.application.ports import MonthlyBudget
    from khoailanggraph.modules.runs.domain.run_choices import RunChoices
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.types.model_id import ModelId
    from khoailanggraph.shared.types.user_id import UserId

# Why a model may not serve an agent role; empty when it may.
type RoleModelProblems = Callable[[AgentRole, ModelId], list[str]]


class RunConfigResolver(Protocol):
    """Resolves the frozen configuration of the runs of a user."""

    async def resolved_json(
        self, project: ProjectSnapshot, user_id: UserId, choices: RunChoices
    ) -> dict[str, object]:
        """The configuration of a run that starts now, as JSON."""
        ...


class ChoiceRules(Protocol):
    """Which settings and models a message may choose."""

    def problems(
        self, choices: RunChoices, role_model_problems: RoleModelProblems
    ) -> list[FieldProblem]:
        """What is not valid in the settings and the models that the message chooses."""
        ...


class RunPolicy:
    """Checks the budget of one user and settles the settings of their new runs."""

    def __init__(
        self,
        user_id: UserId,
        resolver: RunConfigResolver,
        rules: ChoiceRules,
        role_model_problems: RoleModelProblems,
        budget: MonthlyBudget,
    ) -> None:
        self.user_id = user_id
        self._resolver = resolver
        self._rules = rules
        self._role_model_problems = role_model_problems
        self._budget = budget

    async def check_message(self, content: str, choices: RunChoices) -> None:
        """Refuse a message that is empty, chooses what does not exist or has no budget left."""
        if not content.strip():
            raise field_invalid(field="content", message=messages.CONTENT_EMPTY)
        problems = self._rules.problems(choices, self._role_model_problems)
        if problems:
            raise fields_invalid(problems)
        await self.ensure_budget()

    async def ensure_budget(self) -> None:
        """Raise `budget_exceeded` when the month of the user has no budget left."""
        await self._budget.ensure_left(self.user_id)

    async def resolve_config(
        self, project: ProjectSnapshot, choices: RunChoices
    ) -> dict[str, object]:
        """The settings a run starts with, from the choices down to the defaults, as JSON."""
        return await self._resolver.resolved_json(project, self.user_id, choices)
