"""Stopping a run that has not ended."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from khoailanggraph.modules.runs.application.ports import ThreadOfRun
    from khoailanggraph.modules.runs.domain.repositories import InterruptRepository, RunRepository
    from khoailanggraph.modules.runs.domain.run import Run
    from khoailanggraph.shared.types.aggregate_ids import RunId
    from khoailanggraph.shared.types.clock import Clock


# Part of RunService.
class RunCancellation:
    """Stops a run, with the interrupt that waits in it, under the lock of its thread."""

    def __init__(
        self,
        runs: RunRepository,
        interrupts: InterruptRepository,
        *,
        thread: ThreadOfRun,
        clock: Clock,
    ) -> None:
        self._runs = runs
        self._interrupts = interrupts
        self._thread = thread
        self._clock = clock

    async def cancel(self, run_id: RunId) -> Run:
        """Cancel the run and its pending interrupt, keep the stage it reached in its thread, and
        mark the messages that waited for it as not delivered. The lock of the thread is taken
        first, so that a walk or an answer of the run never writes over the cancel. A finished run
        raises `invalid_state`; a run gone since the caller found it raises `not_found`."""
        run = await self._runs.locked(run_id)
        if run is None:
            raise not_found(messages.RUN_NOT_FOUND)
        run.cancel(self._clock())
        for interrupt in await self._interrupts.pending_of_run(run.id):
            interrupt.cancel()
            await self._interrupts.save(interrupt)
        await self._thread.record_stage(run.thread_id, run.current_stage)
        await self._thread.undeliver_pending_messages(run.thread_id)
        await self._runs.save(run)
        return run
