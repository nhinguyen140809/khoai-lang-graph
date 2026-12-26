"""The operations of the projects over fakes of their repositories and ports: who may open a
project, what creating, changing, listing and deleting one checks, and what the first run leaves
on it."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pytest

from khoailanggraph.modules.projects import ProjectStatus
from khoailanggraph.modules.projects.application.first_run import FirstRunNaming, InitialMessages
from khoailanggraph.modules.projects.application.ports import (
    AgentRoles,
    ItemCounts,
    ProjectDataEraser,
    RunDefaultsRules,
    RunOverview,
    UnfinishedRunCounts,
    UnfinishedRuns,
)
from khoailanggraph.modules.projects.application.project_access import ProjectAccess
from khoailanggraph.modules.projects.application.project_summaries import (
    ProjectFilters,
    ProjectSummaries,
)
from khoailanggraph.modules.projects.application.projects import (
    ProjectChangeRules,
    ProjectChanges,
    ProjectDraft,
    ProjectField,
    Projects,
)
from khoailanggraph.modules.projects.domain.project import NAME_FROM_IDEA_LENGTH, Project
from khoailanggraph.modules.projects.domain.repositories import (
    ProjectRepository,
    SyncProjectRepository,
)
from khoailanggraph.modules.projects.infrastructure.schemas import PROJECT_API_NAMES, ProjectPatch
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.texts.language import Language
from khoailanggraph.shared.types.errors import AppError, ErrorCode
from khoailanggraph.shared.types.model_id import ModelId
from khoailanggraph.shared.types.user_id import UserId

if TYPE_CHECKING:
    from collections.abc import Awaitable, Collection, Sequence

    from khoailanggraph.shared.kernel.run_defaults import RunDefaults
    from khoailanggraph.shared.types.errors import FieldProblem

NOW = datetime(2026, 12, 1, tzinfo=UTC)
EARLIER = datetime(2026, 11, 1, tzinfo=UTC)
SUCCEEDED = RunStatus("succeeded")
NOT_A_MODEL = "not a model"


def _project(
    owner_id: UserId,
    *,
    status: ProjectStatus = ProjectStatus.ACTIVE,
    deleted_at: datetime | None = None,
) -> Project:
    return Project(
        id=ProjectId(uuid4()),
        owner_id=owner_id,
        name="Mentoring",
        description=None,
        status=status,
        output_language=Language.EN,
        initial_message_id=None,
        last_activity_at=NOW,
        created_at=EARLIER,
        updated_at=EARLIER,
        deleted_at=deleted_at,
    )


class InMemoryProjectRepository(ProjectRepository):
    def __init__(self, *projects: Project) -> None:
        self.projects = {project.id: project for project in projects}

    async def by_id(self, project_id: ProjectId) -> Project | None:
        return self.projects.get(project_id)

    async def of_owner(
        self, owner_id: UserId, status: ProjectStatus, last_activity_after: datetime | None
    ) -> Sequence[Project]:
        return [p for p in self.projects.values() if p.owner_id == owner_id and p.status == status]

    async def ids_of_owner(self, owner_id: UserId) -> list[ProjectId]:
        return [p.id for p in self.projects.values() if p.owner_id == owner_id]

    async def add(self, project: Project) -> None:
        self.projects[project.id] = project

    async def save(self, project: Project) -> None:
        self.projects[project.id] = project

    async def remove(self, project: Project) -> None:
        del self.projects[project.id]


class FakeRunActivity(RunOverview, UnfinishedRuns):
    def __init__(self, *, unfinished: bool = False) -> None:
        self._unfinished = unfinished
        self.reads: list[Collection[UUID]] = []

    def rollup_status_order(self) -> tuple[RunStatus, ...]:
        return (SUCCEEDED,)

    async def rollup_run_statuses(
        self, project_ids: Collection[ProjectId]
    ) -> dict[ProjectId, RunStatus]:
        self.reads.append(project_ids)
        return dict.fromkeys(project_ids, SUCCEEDED)

    async def unfinished_run_counts(
        self, project_ids: Collection[ProjectId]
    ) -> dict[ProjectId, UnfinishedRunCounts]:
        if not self._unfinished:
            return {}
        return {
            project_id: UnfinishedRunCounts(queued=0, running=1, interrupted=0)
            for project_id in project_ids
        }

    async def has_unfinished_run(self, project_id: ProjectId) -> bool:
        return self._unfinished


class FakeItemCounts(ItemCounts):
    async def live_item_counts(
        self, project_ids: Collection[ProjectId]
    ) -> dict[ProjectId, dict[str, int]]:
        return {}


class InMemorySyncProjectRepository(SyncProjectRepository):
    """The two repositories over the same projects, as a request and a run see them."""

    def __init__(self, *projects: Project) -> None:
        self.projects = {project.id: project for project in projects}

    def by_id(self, project_id: ProjectId) -> Project | None:
        return self.projects.get(project_id)

    def save(self, project: Project) -> None:
        self.projects[project.id] = project


class FakeRunDefaultsRules(RunDefaultsRules):
    def run_defaults_problems(self, prefix: str, defaults: RunDefaults) -> list[FieldProblem]:
        return []


class FakeAgentRoles(AgentRoles):
    def model_problems(self, agent_role: AgentRole, model_id: str) -> list[str]:
        return [NOT_A_MODEL]


async def _vietnamese(user_id: UserId) -> Language:
    return Language.VI


class FakeProjectDataEraser(ProjectDataEraser):
    def __init__(self, name: str, erased: list[str]) -> None:
        self._name = name
        self._erased = erased

    async def erase(self, project_id: ProjectId) -> None:
        self._erased.append(self._name)


def _projects(
    repository: InMemoryProjectRepository,
    runs: FakeRunActivity | None = None,
    erasers: Sequence[ProjectDataEraser] = (),
) -> Projects:
    return Projects(
        repository,
        runs=runs or FakeRunActivity(),
        data_erasers=erasers,
        default_output_language=_vietnamese,
        change_rules=ProjectChangeRules(
            run_defaults_rules=FakeRunDefaultsRules(), agent_roles=FakeAgentRoles()
        ),
        clock=lambda: NOW,
        new_id=uuid4,
    )


def _summaries(
    repository: InMemoryProjectRepository, runs: FakeRunActivity | None = None
) -> ProjectSummaries:
    return ProjectSummaries(repository, runs=runs or FakeRunActivity(), items=FakeItemCounts())


async def _code_of(awaitable: Awaitable[object]) -> ErrorCode:
    with pytest.raises(AppError) as raised:
        await awaitable
    return raised.value.code


async def test_only_the_owner_opens_a_project_that_is_not_deleted() -> None:
    owner = UserId(uuid4())
    own, deleted = _project(owner), _project(owner, deleted_at=NOW)
    access = ProjectAccess(InMemoryProjectRepository(own, deleted))
    assert await access.open_project(own.id, owner) is own
    assert await _code_of(access.open_project(own.id, UserId(uuid4()))) == ErrorCode.NOT_FOUND
    assert await _code_of(access.open_project(deleted.id, owner)) == ErrorCode.NOT_FOUND


async def test_a_new_project_without_a_language_takes_the_language_of_its_owner() -> None:
    project = await _projects(InMemoryProjectRepository()).create(
        UserId(uuid4()), ProjectDraft(name="  Shop  ")
    )
    assert (project.name, project.output_language) == ("Shop", Language.VI)


async def test_a_name_of_only_whitespace_is_refused() -> None:
    created = _projects(InMemoryProjectRepository()).create(
        UserId(uuid4()), ProjectDraft(name="   ")
    )
    assert await _code_of(created) == ErrorCode.VALIDATION_FAILED


async def test_a_model_override_that_may_not_serve_its_role_is_a_problem_at_its_field() -> None:
    project = _project(UserId(uuid4()))
    changes = ProjectChanges(
        given=frozenset({ProjectField.MODEL_OVERRIDES}),
        model_overrides={AgentRole("planner"): ModelId("x")},
    )
    with pytest.raises(AppError) as raised:
        await _projects(InMemoryProjectRepository(project)).update(project, changes)
    assert raised.value.errors == [{"field": "model_overrides.planner", "message": NOT_A_MODEL}]


async def test_an_archived_project_takes_a_new_name_and_stays_archived() -> None:
    project = _project(UserId(uuid4()), status=ProjectStatus.ARCHIVED)

    await _projects(InMemoryProjectRepository(project)).update(
        project, ProjectChanges(given=frozenset({ProjectField.NAME}), name="Coaching")
    )

    assert (project.status, project.name, project.updated_at) == (
        ProjectStatus.ARCHIVED,
        "Coaching",
        NOW,
    )


async def test_the_values_a_project_has_keep_the_time_of_its_last_change() -> None:
    project = _project(UserId(uuid4()))

    await _projects(InMemoryProjectRepository(project)).update(
        project,
        ProjectChanges(
            given=frozenset(
                {ProjectField.NAME, ProjectField.DESCRIPTION, ProjectField.RUN_DEFAULTS}
            ),
            name=" Mentoring ",
            description=project.description,
            run_defaults=project.run_defaults,
        ),
    )

    assert project.updated_at == EARLIER


async def test_a_restore_and_a_new_name_in_one_request_change_both() -> None:
    project = _project(UserId(uuid4()), status=ProjectStatus.ARCHIVED)

    await _projects(InMemoryProjectRepository(project)).update(
        project,
        ProjectChanges(
            given=frozenset({ProjectField.STATUS, ProjectField.NAME}),
            status=ProjectStatus.ACTIVE,
            name="Coaching",
        ),
    )

    assert (project.status, project.name, project.updated_at) == (
        ProjectStatus.ACTIVE,
        "Coaching",
        NOW,
    )


async def test_a_new_name_and_an_archive_in_one_request_change_both() -> None:
    project = _project(UserId(uuid4()))

    await _projects(InMemoryProjectRepository(project)).update(
        project,
        ProjectChanges(
            given=frozenset({ProjectField.NAME, ProjectField.STATUS}),
            status=ProjectStatus.ARCHIVED,
            name="Coaching",
        ),
    )

    assert (project.status, project.name) == (ProjectStatus.ARCHIVED, "Coaching")


async def test_a_status_that_the_project_has_already_changes_nothing() -> None:
    project = _project(UserId(uuid4()))

    await _projects(InMemoryProjectRepository(project)).update(
        project,
        ProjectChanges(given=frozenset({ProjectField.STATUS}), status=ProjectStatus.ACTIVE),
    )

    assert project.updated_at == EARLIER


@pytest.mark.parametrize("operation", ["update", "delete"])
async def test_a_deleted_project_takes_no_change(operation: str) -> None:
    project = _project(UserId(uuid4()), deleted_at=EARLIER)
    projects = _projects(InMemoryProjectRepository(project))

    changing = (
        projects.update(
            project, ProjectChanges(given=frozenset({ProjectField.NAME}), name="Coaching")
        )
        if operation == "update"
        else projects.delete(project)
    )

    assert await _code_of(changing) == ErrorCode.NOT_FOUND
    assert (project.name, project.deleted_at) == ("Mentoring", EARLIER)


async def test_a_project_with_an_unfinished_run_is_not_deleted() -> None:
    project = _project(UserId(uuid4()))
    deleting = _projects(
        InMemoryProjectRepository(project), FakeRunActivity(unfinished=True)
    ).delete(project)
    assert await _code_of(deleting) == ErrorCode.INVALID_STATE
    assert project.deleted_at is None


async def test_a_list_filter_of_no_run_keeps_only_the_projects_without_a_run() -> None:
    owner = UserId(uuid4())
    summaries = _summaries(InMemoryProjectRepository(_project(owner)))

    without_run = await summaries.summaries(owner, ProjectFilters(rollup_run_statuses=(None,)))
    succeeded = await summaries.summaries(owner, ProjectFilters(rollup_run_statuses=(SUCCEEDED,)))

    assert without_run == []
    assert len(succeeded) == 1


async def test_a_list_reads_the_runs_once_for_all_its_projects() -> None:
    owner = UserId(uuid4())
    runs = FakeRunActivity()
    listing = _summaries(
        InMemoryProjectRepository(_project(owner), _project(owner), _project(owner)), runs
    )
    summaries = await listing.summaries(owner, ProjectFilters())
    assert [summary.rollup_run_status for summary in summaries] == [SUCCEEDED] * 3
    assert [len(read) for read in runs.reads] == [3]


async def test_only_the_first_message_that_starts_a_run_is_kept() -> None:
    project = _project(UserId(uuid4()))
    initial_messages = InitialMessages(InMemoryProjectRepository(project))
    first, second = uuid4(), uuid4()
    await initial_messages.record_initial_message(project.id, first)
    await initial_messages.record_initial_message(project.id, second)
    assert project.initial_message_id == first


def test_a_project_without_a_name_takes_the_idea_cut_at_the_longest_name() -> None:
    project = replace(_project(UserId(uuid4())), name=None)
    naming = FirstRunNaming(InMemorySyncProjectRepository(project))
    idea = "  Rate   mentors " + "x" * NAME_FROM_IDEA_LENGTH
    name = naming.name_from_idea(project.id, idea)
    assert name is not None
    assert name.startswith("Rate mentors x")
    assert len(name) == NAME_FROM_IDEA_LENGTH
    assert naming.name_from_idea(project.id, "Another idea") is None, "a name is never replaced"


def test_an_idea_of_only_whitespace_leaves_the_project_without_a_name() -> None:
    project = replace(_project(UserId(uuid4())), name=None)
    assert (
        FirstRunNaming(InMemorySyncProjectRepository(project)).name_from_idea(project.id, "   ")
        is None
    )
    assert project.name is None


def test_every_field_of_a_change_of_the_api_is_a_project_field() -> None:
    api_names = {PROJECT_API_NAMES.get(field, field) for field in ProjectField}
    assert set(ProjectPatch.model_fields) == api_names
    assert set(PROJECT_API_NAMES) <= {str(field) for field in Project.__dataclass_fields__}


async def test_deleting_a_project_erases_its_data_in_order_and_removes_the_project() -> None:
    project = _project(UserId(uuid4()))
    repository = InMemoryProjectRepository(project)
    erased: list[str] = []
    erasers = [FakeProjectDataEraser(name, erased) for name in ("runs", "threads")]

    await _projects(repository, erasers=erasers).delete(project)

    assert (erased, project.id in repository.projects) == (["runs", "threads"], False)


async def test_a_project_with_an_unfinished_run_keeps_its_data() -> None:
    project = _project(UserId(uuid4()))
    erased: list[str] = []

    with pytest.raises(AppError):
        await _projects(
            InMemoryProjectRepository(project),
            FakeRunActivity(unfinished=True),
            [FakeProjectDataEraser("runs", erased)],
        ).delete(project)

    assert erased == []
