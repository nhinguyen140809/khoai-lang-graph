"""What the operations of the runs need from outside the module, each named after the need; the
composition root fills them."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, RunId, ThreadId
from khoailanggraph.shared.types.user_id import UserId

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence
    from uuid import UUID

    from khoailanggraph.modules.runs.domain.run import Run
    from khoailanggraph.modules.runs.domain.run_choices import RunChoices
    from khoailanggraph.shared.kernel.run_event_type import RunEventType
    from khoailanggraph.shared.kernel.stage_name import StageName

# The check of whether a user, the second argument, may open a project, the first one.
type ProjectAccessCheck = Callable[[ProjectId, UserId], Awaitable[bool]]


class RunEventsBesideWalk(Protocol):
    """The events of a run that may be walking, written apart from the walk: the walk may hold the
    row of the run while it waits for the next sequence, so the event is never written in a
    transaction that also holds the run."""

    async def commit_and_append(
        self, run_id: RunId, event: RunEventType, data: Mapping[str, object]
    ) -> int:
        """Commit what the transaction wrote, then write and commit the next event of the run;
        returns its sequence."""
        ...


class KeptRunStates(Protocol):
    """The workflow states that the walks of the runs kept between two steps."""

    def kept_state(
        self, workflow_name: str, workflow_version: int, run_id: RunId, checkpoint_id: str
    ) -> Mapping[str, object] | None:
        """The state with this id in the thread of the run; None when the thread does not keep
        it."""
        ...


class KeptRunCalls(Protocol):
    """The calls that the steps of the runs kept, so that a step that runs again does not call
    them again."""

    async def forget(self, run_id: RunId) -> None:
        """Forget the calls that every step of the run kept."""
        ...


class MonthlyBudget(Protocol):
    """The budget of the month of a user, which new work of a model spends."""

    async def ensure_left(self, user_id: UserId) -> None:
        """Raise `budget_exceeded` when the month of the user has no budget left."""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class RetrySettings:
    """The settings that the retry of a run starts with: its frozen configuration, resolved now,
    and the choices of the sender of the run it retries, which the new run keeps in its input."""

    config: Mapping[str, object]
    choices: RunChoices


class RetrySettingsResolution(Protocol):
    """The settings of the retry of a run, with what its sender chose for the run it retries."""

    async def resolve(self, run: Run, user_id: UserId) -> RetrySettings:
        """The settings of a retry of the run by the user; a thread or a project that the user may
        not open raises `not_found`."""
        ...


@dataclass(frozen=True, slots=True)
class WaitingMessage:
    """A message of the user that waits in a thread, and the run it waits for, if any."""

    id: UUID
    run_id: RunId | None


class ThreadOfRun(Protocol):
    """What the end of a run changes in its thread."""

    async def record_stage(self, thread_id: ThreadId, stage: StageName) -> None:
        """Keep the stage that the latest run of the thread reached."""
        ...

    async def waiting_messages(self, thread_id: ThreadId) -> Sequence[WaitingMessage]:
        """The messages of the user in the thread that wait for a run, in the order they were
        sent."""
        ...

    async def undeliver_messages(self, message_ids: Collection[UUID]) -> None:
        """Mark the messages, which a run ended without taking in, as not delivered."""
        ...
