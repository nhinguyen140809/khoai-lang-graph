"""The calls that the steps of the runs kept, forgotten for the runs from outside a walk."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from khoailanggraph.modules.runs import KeptRunCalls

if TYPE_CHECKING:
    from khoailanggraph.modules.execution.application.walk.step_calls import CallResults
    from khoailanggraph.shared.kernel.aggregate_ids import RunId


class StoreKeptRunCalls(KeptRunCalls):
    """Forgets the calls of a run in the store of the process. The store answers the walks too, on
    one connection that it locks, so the forget runs on a thread of its own and the event loop
    does not wait for it."""

    def __init__(self, results: CallResults) -> None:
        self._results = results

    async def forget(self, run_id: RunId) -> None:
        """See the port."""
        await asyncio.to_thread(self._results.forget, run_id)
