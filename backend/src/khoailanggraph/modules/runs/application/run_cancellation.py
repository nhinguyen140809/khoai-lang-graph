"""Stopping a run that has not ended."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.modules.runs.domain.run import takes_waiting_message
from khoailanggraph.shared.kernel.run_event_type import RunEventType
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from khoailanggraph.modules.runs.application.ports import (
        KeptRunCalls,
        RunEventsBesideWalk,
        ThreadOfRun,
    )
    from khoailanggraph.modules.runs.domain.repositories import (
        InterruptRepository,
        RunRepository,
        WaitingStepRepository,
    )
    from khoailanggraph.modules.runs.domain.run import Run
    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.time.clock import Clock


# Part of RunService.
class RunCancellation:
    """Stops a run, with the interrupt and the step that wait in it, under the lock of its
    thread."""

    def __init__(  # noqa: PLR0913 - the stores that a cancel changes, and its clock
        self,
        runs: RunRepository,
        interrupts: InterruptRepository,
        steps: WaitingStepRepository,
        *,
        thread: ThreadOfRun,
        events: RunEventsBesideWalk,
        kept_calls: KeptRunCalls,
        clock: Clock,
    ) -> None:
        self._runs = runs
        self._interrupts = interrupts
        self._steps = steps
        self._thread = thread
        self._events = events
        self._kept_calls = kept_calls
        self._clock = clock

    async def cancel(self, run_id: RunId) -> Run:
        """Cancel the run, its pending interrupt and the step that waits for it, keep the stage
        it reached in its thread, and mark the messages that waited for it as not delivered. The
        lock of the thread is taken first, so that a walk or an answer of the run never writes
        over the cancel. The cancel is committed, then the stream of the run is told that it is
        done, and the calls that its steps kept are forgotten: no step of it runs again. A
        finished run raises `invalid_state`; a run gone since the caller found it raises
        `not_found`."""
        run = await self._runs.locked(run_id)
        if run is None:
            raise not_found(messages.RUN_NOT_FOUND)
        run.cancel(self._clock())
        for interrupt in await self._interrupts.pending_of_run(run.id):
            interrupt.cancel()
            await self._interrupts.save(interrupt)
        for step in await self._steps.waiting_of_run(run.id):
            step.drop_wait(self._clock(), messages.STEP_CANCELLED_WHILE_WAITING)
            await self._steps.save(step)
        await self._thread.record_stage(run.thread_id, run.current_stage)
        await self._undeliver_waiting_messages(run)
        await self._runs.save(run)
        done = {"status": RunStatus.CANCELLED}
        last = await self._events.commit_and_append(run.id, RunEventType.DONE, done)
        await self._kept_calls.forget(run.id)
        run.note_last_event(last, self._clock())
        await self._runs.save(run)
        return run

    async def _undeliver_waiting_messages(self, run: Run) -> None:
        """Mark the messages that the run would have taken as not delivered; a message that waits
        for another run that is not finished stays for it."""
        taken = []
        for message in await self._thread.waiting_messages(run.thread_id):
            waited = None if message.run_id is None else await self._runs.by_id(message.run_id)
            if takes_waiting_message(
                run.id, message.run_id, None if waited is None else waited.status
            ):
                taken.append(message.id)
        await self._thread.undeliver_messages(taken)
