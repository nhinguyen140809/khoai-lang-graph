"""What the operations of the projects need from outside the module, besides the repository,
the clock and the ids of the shared types: the language a user writes in, the activity of the runs
and the items of a project, and the rules of the workflow that the run defaults and the models of
a project follow."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.shared.texts.language import Language

if TYPE_CHECKING:
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.kernel.run_defaults import RunDefaults
    from khoailanggraph.shared.kernel.run_status import RunStatus
    from khoailanggraph.shared.types.errors import FieldProblem
    from khoailanggraph.shared.types.model_id import ModelId
    from khoailanggraph.shared.types.user_id import UserId

# The language that the documents of a new project of a user are written in.
type DefaultOutputLanguage = Callable[[UserId], Awaitable[Language]]


@dataclass(frozen=True, slots=True, kw_only=True)
class UnfinishedRunCounts:
    """How many runs of a project wait in the queue, run, or wait for a review."""

    queued: int
    running: int
    interrupted: int


class RunOverview(Protocol):
    """The runs of some projects, as a list of projects shows them; each read takes the projects
    together, so a list of projects costs one query per read."""

    def rollup_status_order(self) -> Sequence[RunStatus]:
        """The statuses a project may roll up to, from the one that needs the user most."""
        ...

    async def rollup_run_statuses(
        self, project_ids: Collection[ProjectId]
    ) -> Mapping[ProjectId, RunStatus]:
        """The status that the latest run of each conversation of each project rolls up to: the
        one that needs the user most; a project before its first run is missing."""
        ...

    async def unfinished_run_counts(
        self, project_ids: Collection[ProjectId]
    ) -> Mapping[ProjectId, UnfinishedRunCounts]:
        """How many runs of each project are not finished, by status; a project whose runs are
        all finished is missing."""
        ...


class UnfinishedRuns(Protocol):
    """Whether a project has a run that is not finished."""

    async def has_unfinished_run(self, project_id: ProjectId) -> bool:
        """Whether a run of the project is queued, running or waiting for a review."""
        ...


class ItemCounts(Protocol):
    """The items of the documents of some projects, read together."""

    async def live_item_counts(
        self, project_ids: Collection[ProjectId]
    ) -> Mapping[ProjectId, Mapping[str, int]]:
        """How many items of each kind each project holds, the deleted ones left out; a kind
        without items, and a project without any, is missing."""
        ...


class RunDefaultsRules(Protocol):
    """The rules of the workflow that the run defaults of a project follow."""

    def run_defaults_problems(self, prefix: str, defaults: RunDefaults) -> list[FieldProblem]:
        """The problems of run defaults, each at the path of its field under `prefix`."""
        ...


class AgentRoles(Protocol):
    """Which models may serve each agent role of the workflow."""

    def model_problems(self, agent_role: AgentRole, model_id: ModelId) -> list[str]:
        """Why a model may not serve an agent role; empty when it may."""
        ...


class ProjectDataEraser(Protocol):
    """The data of a project that one module keeps, which is erased when the project is deleted.
    It never commits: the erasers of a deletion run in one transaction."""

    async def erase(self, project_id: ProjectId) -> None:
        """Delete everything that the module keeps for the project."""
        ...
