"""The operations of the threads over fakes of their repository and ports: who may open a thread,
what creating, changing and deleting one checks, and what a list of threads reads of the runs."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

from khoailanggraph.modules.threads.application.facade import ThreadSnapshot
from khoailanggraph.modules.threads.application.ports import ThreadRunOverview, UnfinishedThreadRuns
from khoailanggraph.modules.threads.application.thread_access import ThreadAccess
from khoailanggraph.modules.threads.application.thread_summaries import ThreadSummaries
from khoailanggraph.modules.threads.application.threads import ThreadChanges, ThreadField, Threads
from khoailanggraph.modules.threads.domain import messages
from khoailanggraph.modules.threads.domain.repositories import (
    ThreadReadRepository,
    ThreadWriteRepository,
)
from khoailanggraph.modules.threads.domain.thread import Thread, ThreadPage, ThreadStatus
from khoailanggraph.modules.threads.infrastructure.api.schemas import ThreadPatch, thread_changes
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, RunId, ThreadId
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.types.errors import AppError, ErrorCode, not_found
from khoailanggraph.shared.types.user_id import UserId

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

NOW = datetime(2026, 12, 1, tzinfo=UTC)
LATER = datetime(2026, 12, 2, tzinfo=UTC)
PROJECT_NOT_FOUND = "The project does not exist."


def _thread(
    project_id: ProjectId,
    *,
    status: ThreadStatus = ThreadStatus.ACTIVE,
    deleted_at: datetime | None = None,
) -> Thread:
    return Thread(
        id=ThreadId(uuid4()),
        project_id=project_id,
        created_by=uuid4(),
        title=None,
        status=status,
        current_stage=None,
        last_message_at=NOW,
        created_at=NOW,
        updated_at=NOW,
        deleted_at=deleted_at,
    )


class InMemoryThreadRepository(ThreadReadRepository, ThreadWriteRepository):
    def __init__(self, *threads: Thread) -> None:
        self.threads = {thread.id: thread for thread in threads}
        self.calls: list[str] = []

    async def by_id(self, thread_id: ThreadId) -> Thread | None:
        return self.threads.get(thread_id)

    async def page_of_projects(
        self, project_ids: Collection[ProjectId], *, cursor: int, limit: int
    ) -> ThreadPage:
        live = [
            thread
            for thread in self.threads.values()
            if thread.project_id in project_ids and not thread.is_deleted()
        ]
        end = cursor + limit
        return ThreadPage(threads=live[cursor:end], next_cursor=end if end < len(live) else None)

    async def add(self, thread: Thread) -> None:
        self.threads[thread.id] = thread

    async def save(self, thread: Thread) -> None:
        self.threads[thread.id] = thread

    async def lock(self, thread_id: ThreadId) -> None:
        self.calls.append("lock")


class FakeThreadRuns(ThreadRunOverview, UnfinishedThreadRuns):
    """The runs of the threads: one unfinished run per thread when `unfinished`; it records the
    reads, in order with the locks of the repository that it shares the call list with."""

    def __init__(self, calls: list[str], *, unfinished: bool = False) -> None:
        self._calls = calls
        self._unfinished = unfinished
        self.run_id = RunId(uuid4())
        self.reads: list[Collection[ThreadId]] = []

    async def active_run_ids(self, thread_ids: Collection[ThreadId]) -> dict[ThreadId, RunId]:
        self.reads.append(thread_ids)
        return dict.fromkeys(thread_ids, self.run_id) if self._unfinished else {}

    async def latest_run_statuses(
        self, thread_ids: Collection[ThreadId]
    ) -> dict[ThreadId, RunStatus]:
        self.reads.append(thread_ids)
        return dict.fromkeys(thread_ids, RunStatus.SUCCEEDED)

    async def has_unfinished_run(self, thread_id: ThreadId) -> bool:
        self._calls.append("runs")
        return self._unfinished


class FakeProjects:
    """The projects that one user may open."""

    def __init__(self, user_id: UserId, *project_ids: ProjectId) -> None:
        self._user_id = user_id
        self._project_ids = list(project_ids)

    async def is_open_to(self, project_id: ProjectId, user_id: UserId) -> bool:
        return user_id == self._user_id and project_id in self._project_ids

    async def open_project(self, project_id: ProjectId, user_id: UserId) -> None:
        if not await self.is_open_to(project_id, user_id):
            raise not_found(PROJECT_NOT_FOUND)

    async def ids_open_to(self, user_id: UserId) -> Sequence[ProjectId]:
        return self._project_ids if user_id == self._user_id else []


def _threads(
    repository: InMemoryThreadRepository, projects: FakeProjects, *, unfinished: bool = False
) -> Threads:
    return Threads(
        repository,
        ensure_project_open=projects.open_project,
        runs=FakeThreadRuns(repository.calls, unfinished=unfinished),
        clock=lambda: LATER,
        new_id=uuid4,
    )


def _summaries(
    repository: InMemoryThreadRepository, projects: FakeProjects, runs: FakeThreadRuns
) -> ThreadSummaries:
    return ThreadSummaries(
        repository,
        ensure_project_open=projects.open_project,
        accessible_project_ids=projects.ids_open_to,
        runs=runs,
    )


async def test_a_thread_of_a_project_that_the_user_may_open_is_found() -> None:
    user_id, project_id = UserId(uuid4()), ProjectId(uuid4())
    thread = _thread(project_id)
    access = ThreadAccess(
        InMemoryThreadRepository(thread), FakeProjects(user_id, project_id).is_open_to
    )

    assert await access.open_thread(thread.id, user_id) is thread


@pytest.mark.parametrize("case", ["deleted", "another user", "missing"])
async def test_any_other_thread_answers_that_the_thread_does_not_exist(case: str) -> None:
    user_id, project_id = UserId(uuid4()), ProjectId(uuid4())
    thread = _thread(project_id, deleted_at=NOW if case == "deleted" else None)
    projects = FakeProjects(UserId(uuid4()) if case == "another user" else user_id, project_id)
    access = ThreadAccess(InMemoryThreadRepository(thread), projects.is_open_to)
    thread_id = ThreadId(uuid4()) if case == "missing" else thread.id

    with pytest.raises(AppError) as raised:
        await access.open_thread(thread_id, user_id)

    assert raised.value.code == ErrorCode.NOT_FOUND
    assert str(raised.value) == messages.THREAD_NOT_FOUND


async def test_a_new_thread_has_no_title_and_belongs_to_its_creator() -> None:
    user_id, project_id = UserId(uuid4()), ProjectId(uuid4())
    repository = InMemoryThreadRepository()

    thread = await _threads(repository, FakeProjects(user_id, project_id)).create(
        project_id, user_id
    )

    assert repository.threads[thread.id] == thread
    assert (thread.title, thread.status, thread.created_by) == (None, ThreadStatus.ACTIVE, user_id)
    assert thread.created_at == thread.last_message_at == LATER


async def test_a_thread_of_a_project_that_the_user_may_not_open_is_not_created() -> None:
    repository = InMemoryThreadRepository()

    with pytest.raises(AppError) as raised:
        await _threads(repository, FakeProjects(UserId(uuid4()))).create(
            ProjectId(uuid4()), UserId(uuid4())
        )

    assert raised.value.code == ErrorCode.NOT_FOUND
    assert repository.threads == {}


async def test_a_change_takes_a_trimmed_title_and_a_status() -> None:
    thread = _thread(ProjectId(uuid4()))
    repository = InMemoryThreadRepository(thread)
    changes = ThreadChanges(
        given=frozenset(ThreadField), title="  Interview plan ", status=ThreadStatus.ARCHIVED
    )

    changed = await _threads(repository, FakeProjects(UserId(uuid4()))).update(thread, changes)

    assert (changed.title, changed.status, changed.updated_at) == (
        "Interview plan",
        ThreadStatus.ARCHIVED,
        LATER,
    )


async def test_a_blank_title_and_a_missing_status_are_both_reported() -> None:
    thread = _thread(ProjectId(uuid4()))
    changes = ThreadChanges(given=frozenset(ThreadField), title="   ", status=None)

    with pytest.raises(AppError) as raised:
        await _threads(InMemoryThreadRepository(thread), FakeProjects(UserId(uuid4()))).update(
            thread, changes
        )

    assert raised.value.errors == [
        {"field": ThreadField.TITLE, "message": messages.TITLE_EMPTY},
        {"field": ThreadField.STATUS, "message": messages.STATUS_MISSING},
    ]
    assert thread.updated_at == NOW


def test_a_patch_names_only_the_fields_that_it_gives() -> None:
    changes = thread_changes(ThreadPatch.model_validate({"title": "Plan"}))

    assert changes.given == {ThreadField.TITLE}
    assert all(field.value in ThreadPatch.model_fields for field in ThreadField)


async def test_an_archived_thread_takes_a_new_title_and_stays_archived() -> None:
    thread = _thread(ProjectId(uuid4()), status=ThreadStatus.ARCHIVED)

    await _threads(InMemoryThreadRepository(thread), FakeProjects(UserId(uuid4()))).update(
        thread, ThreadChanges(given=frozenset({ThreadField.TITLE}), title="Plan")
    )

    assert (thread.title, thread.status, thread.updated_at) == (
        "Plan",
        ThreadStatus.ARCHIVED,
        LATER,
    )


def test_the_title_a_thread_has_keeps_the_time_of_its_last_change() -> None:
    thread = _thread(ProjectId(uuid4()))
    thread.rename("Plan", NOW)

    thread.rename(" Plan ", LATER)

    assert (thread.title, thread.updated_at) == ("Plan", NOW)


async def test_a_title_and_an_archive_in_one_request_change_both() -> None:
    thread = _thread(ProjectId(uuid4()))

    await _threads(InMemoryThreadRepository(thread), FakeProjects(UserId(uuid4()))).update(
        thread,
        ThreadChanges(given=frozenset(ThreadField), title="Plan", status=ThreadStatus.ARCHIVED),
    )

    assert (thread.title, thread.status) == ("Plan", ThreadStatus.ARCHIVED)


async def test_a_status_that_the_thread_has_already_changes_nothing() -> None:
    thread = _thread(ProjectId(uuid4()))

    await _threads(InMemoryThreadRepository(thread), FakeProjects(UserId(uuid4()))).update(
        thread, ThreadChanges(given=frozenset({ThreadField.STATUS}), status=ThreadStatus.ACTIVE)
    )

    assert thread.updated_at == NOW


async def test_a_deleted_thread_takes_no_change() -> None:
    thread = _thread(ProjectId(uuid4()), deleted_at=NOW)
    threads = _threads(InMemoryThreadRepository(thread), FakeProjects(UserId(uuid4())))

    with pytest.raises(AppError) as renaming:
        await threads.update(
            thread, ThreadChanges(given=frozenset({ThreadField.TITLE}), title="Plan")
        )
    with pytest.raises(AppError) as deleting:
        await threads.delete(thread)

    assert renaming.value.code == deleting.value.code == ErrorCode.NOT_FOUND
    assert (thread.title, thread.deleted_at) == (None, NOW)


async def test_a_delete_takes_the_lock_of_the_thread_before_reading_its_runs() -> None:
    thread = _thread(ProjectId(uuid4()))
    repository = InMemoryThreadRepository(thread)

    await _threads(repository, FakeProjects(UserId(uuid4()))).delete(thread)

    assert repository.calls == ["lock", "runs"]
    assert repository.threads[thread.id].deleted_at == LATER


async def test_a_thread_with_an_unfinished_run_is_not_deleted() -> None:
    thread = _thread(ProjectId(uuid4()))
    repository = InMemoryThreadRepository(thread)

    with pytest.raises(AppError) as raised:
        await _threads(repository, FakeProjects(UserId(uuid4())), unfinished=True).delete(thread)

    assert raised.value.code == ErrorCode.INVALID_STATE
    assert thread.deleted_at is None


async def test_a_page_of_threads_reads_the_runs_once_for_all_its_threads() -> None:
    user_id, project_id = UserId(uuid4()), ProjectId(uuid4())
    threads = [_thread(project_id) for _ in range(3)]
    repository = InMemoryThreadRepository(*threads)
    runs = FakeThreadRuns(repository.calls, unfinished=True)

    page = await _summaries(repository, FakeProjects(user_id, project_id), runs).of_project(
        project_id, user_id, cursor=0, limit=10
    )

    assert len(runs.reads) == 2
    assert [summary.active_run_id for summary in page.summaries] == [runs.run_id] * 3
    assert {summary.latest_run_status for summary in page.summaries} == {RunStatus.SUCCEEDED}


async def test_the_threads_of_a_user_leave_out_the_projects_they_may_not_open() -> None:
    user_id, open_project_id, other_project_id = (
        UserId(uuid4()),
        ProjectId(uuid4()),
        ProjectId(uuid4()),
    )
    mine, other = _thread(open_project_id), _thread(other_project_id)
    repository = InMemoryThreadRepository(mine, other)
    summaries = _summaries(
        repository, FakeProjects(user_id, open_project_id), FakeThreadRuns(repository.calls)
    )

    every_project = await summaries.of_user(user_id, None, cursor=0, limit=10)
    one_project = await summaries.of_user(user_id, other_project_id, cursor=0, limit=10)

    assert [summary.thread for summary in every_project.summaries] == [mine]
    assert one_project.summaries == []


def test_a_snapshot_of_a_thread_is_a_copy_that_does_not_follow_it() -> None:
    thread = _thread(ProjectId(uuid4()))
    snapshot = ThreadSnapshot.of(thread)
    moved = replace(thread, project_id=ProjectId(uuid4()))

    assert (snapshot.id, snapshot.project_id) == (thread.id, thread.project_id)
    assert snapshot.project_id != moved.project_id
