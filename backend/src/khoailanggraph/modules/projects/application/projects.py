"""Creating, changing and deleting the projects of a user."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from khoailanggraph.modules.projects.domain import messages
from khoailanggraph.modules.projects.domain.project import Project, ProjectStatus
from khoailanggraph.shared.entities.field_changes import FieldChanges
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.types.errors import (
    FieldProblem,
    field_invalid,
    fields_invalid,
    invalid_state,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.projects.application.ports import (
        AgentRoles,
        DefaultOutputLanguage,
        ProjectDataEraser,
        RunDefaultsRules,
        UnfinishedRuns,
    )
    from khoailanggraph.modules.projects.domain.repositories import ProjectRepository
    from khoailanggraph.shared.ids.id_source import IdSource
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.run_defaults import RunDefaults
    from khoailanggraph.shared.texts.language import Language
    from khoailanggraph.shared.time.clock import Clock
    from khoailanggraph.shared.types.model_id import ModelId
    from khoailanggraph.shared.types.user_id import UserId


class ProjectField(StrEnum):
    """A field of a project that a change may name, by its name in `Project`; a problem of a
    change names its field so."""

    NAME = "name"
    DESCRIPTION = "description"
    STATUS = "status"
    RUN_DEFAULTS = "run_defaults"
    MODEL_OVERRIDES = "model_overrides"


@dataclass(frozen=True, slots=True, kw_only=True)
class ProjectDraft:
    """A new project; a language left out is the default language of the owner."""

    name: str | None = None
    description: str | None = None
    output_language: Language | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ProjectChanges(FieldChanges[ProjectField]):
    """The fields of a project to change; a field given as None is a problem, except the
    description."""

    name: str | None = None
    description: str | None = None
    status: ProjectStatus | None = None
    run_defaults: RunDefaults | None = None
    model_overrides: dict[AgentRole, ModelId] | None = None


class Projects:
    """Creates, changes and deletes the projects of their owner."""

    def __init__(  # noqa: PLR0913 - one port for each thing that a change reads
        self,
        projects: ProjectRepository,
        *,
        runs: UnfinishedRuns,
        data_erasers: Sequence[ProjectDataEraser],
        default_output_language: DefaultOutputLanguage,
        change_rules: ProjectChangeRules,
        clock: Clock,
        new_id: IdSource,
    ) -> None:
        self._projects = projects
        self._runs = runs
        self._data_erasers = data_erasers
        self._default_output_language = default_output_language
        self._change_rules = change_rules
        self._clock = clock
        self._new_id = new_id

    async def create(self, owner_id: UserId, draft: ProjectDraft) -> Project:
        """Create a project. A name of only whitespace is a problem; no name at all is not: the
        first run names the project."""
        name = None if draft.name is None else draft.name.strip()
        if name == "":
            raise field_invalid(field=ProjectField.NAME, message=messages.NAME_EMPTY)
        now = self._clock()
        project = Project(
            id=ProjectId(self._new_id()),
            owner_id=owner_id,
            name=name,
            description=draft.description,
            status=ProjectStatus.ACTIVE,
            output_language=draft.output_language or await self._default_output_language(owner_id),
            initial_message_id=None,
            last_activity_at=now,
            created_at=now,
            updated_at=now,
            deleted_at=None,
        )
        await self._projects.add(project)
        return project

    async def update(self, project: Project, changes: ProjectChanges) -> Project:
        """Change the fields that the changes name, after checking all of them."""
        problems = self._change_rules.problems(changes)
        if problems:
            raise fields_invalid(problems)
        given, now = changes.given, self._clock()
        if ProjectField.NAME in given and changes.name is not None:
            project.rename(changes.name, now)
        if ProjectField.DESCRIPTION in given:
            project.describe(changes.description, now)
        if ProjectField.RUN_DEFAULTS in given and changes.run_defaults is not None:
            project.change_run_defaults(changes.run_defaults, now)
        if ProjectField.MODEL_OVERRIDES in given and changes.model_overrides is not None:
            project.change_model_overrides(dict(changes.model_overrides), now)
        if ProjectField.STATUS in given:
            if changes.status is ProjectStatus.ARCHIVED:
                project.archive(now)
            elif changes.status is ProjectStatus.ACTIVE:
                project.restore(now)
        await self._projects.save(project)
        return project

    async def delete(self, project: Project) -> None:
        """Delete a project for good, with everything that belongs to it: each module erases what
        it keeps for the project, in the order of the erasers, then the project goes. A project
        with a run that is not finished is refused: the run is stopped first."""
        if await self._runs.has_unfinished_run(project.id):
            raise invalid_state(messages.PROJECT_RUN_UNFINISHED)
        project.delete(self._clock())
        for eraser in self._data_erasers:
            await eraser.erase(project.id)
        await self._projects.remove(project)


class ProjectChangeRules:
    """What the changes of a project must hold: a name with more than whitespace, a status, run
    defaults that follow the workflow, and a model for each role that may serve it."""

    def __init__(self, *, run_defaults_rules: RunDefaultsRules, agent_roles: AgentRoles) -> None:
        self._run_defaults_rules = run_defaults_rules
        self._agent_roles = agent_roles

    def problems(self, changes: ProjectChanges) -> list[FieldProblem]:
        """The problems of the changes: the name is a text with more than whitespace, the run
        defaults follow the rules of the workflow, and each model may serve its role."""
        given = changes.given
        problems: list[FieldProblem] = []
        if ProjectField.NAME in given and (changes.name is None or not changes.name.strip()):
            problems.append({"field": ProjectField.NAME, "message": messages.NAME_EMPTY})
        if ProjectField.STATUS in given and changes.status is None:
            problems.append({"field": ProjectField.STATUS, "message": messages.STATUS_MISSING})
        if ProjectField.RUN_DEFAULTS in given:
            problems += (
                [{"field": ProjectField.RUN_DEFAULTS, "message": messages.RUN_DEFAULTS_MISSING}]
                if changes.run_defaults is None
                else self._run_defaults_rules.run_defaults_problems(
                    ProjectField.RUN_DEFAULTS, changes.run_defaults
                )
            )
        if ProjectField.MODEL_OVERRIDES in given:
            problems += (
                [{"field": ProjectField.MODEL_OVERRIDES, "message": messages.MODELS_MISSING}]
                if changes.model_overrides is None
                else self._model_problems(changes.model_overrides)
            )
        return problems

    def _model_problems(self, model_overrides: Mapping[AgentRole, ModelId]) -> list[FieldProblem]:
        return [
            {"field": f"{ProjectField.MODEL_OVERRIDES}.{agent_role}", "message": message}
            for agent_role, model_id in model_overrides.items()
            for message in self._agent_roles.model_problems(agent_role, model_id)
        ]
