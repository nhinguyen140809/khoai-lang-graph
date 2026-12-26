"""The recording of the run of a reply over the session of the caller: the run state changes in a
synchronous unit of that session, in its transaction."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.assistant.adapters import handed_on_log
from khoailanggraph.modules.execution.application.replies.reply_recording import (
    ReplyRunRecording,
    ReplyRunStores,
)
from khoailanggraph.modules.execution.application.replies.reply_run_state import (
    RunStateStores,
    RunStateUnit,
)
from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.modules.runs.adapters import run_event_log, run_step_store, run_store
from khoailanggraph.modules.threads.adapters import async_thread_message_store
from khoailanggraph.modules.usage.adapters import sync_cost_ledger
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.time.system_clock import utcnow

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session


class SqlRunStateUnit(RunStateUnit):
    """The stores of the run state over the synchronous side of an async session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def write[T](self, work: Callable[[RunStateStores], T]) -> T:
        """See the port."""

        def run(sync: Session) -> T:
            return work(
                RunStateStores(
                    runs=run_store(sync),
                    steps=run_step_store(sync),
                    events=run_event_log(sync),
                    costs=sync_cost_ledger(sync),
                    clock=utcnow,
                    new_id=new_id,
                )
            )

        return await self._session.run_sync(run)


def reply_run_recording(session: AsyncSession) -> ReplyRunRecording:
    """The recording of the runs of replies, over the session of the caller."""
    stores = ReplyRunStores(
        projects=projects_facade(session),
        messages=async_thread_message_store(session),
        run_state=SqlRunStateUnit(session),
        handed_on=handed_on_log(session),
    )
    return ReplyRunRecording(stores, clock=utcnow, new_id=new_id)
