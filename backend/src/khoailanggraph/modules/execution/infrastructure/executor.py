"""Where the jobs of the runs execute: on a thread of the API process, or inside the request in
`inline` mode."""

from __future__ import annotations

import asyncio
import threading
from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.adapters import RunExecutionMode

if TYPE_CHECKING:
    from collections.abc import Callable


class RunExecutor:
    """Where the jobs of the runs execute: on a thread of the process, or inline."""

    def __init__(self, mode: RunExecutionMode) -> None:
        self.inline = mode == RunExecutionMode.INLINE
        self._threads: list[threading.Thread] = []

    async def submit(self, job: Callable[[], None]) -> None:
        """Start a job. Inline mode waits for it to end or to pause at a review."""
        if self.inline:
            await asyncio.to_thread(job)
            return
        thread = threading.Thread(target=job, daemon=True, name="run-executor")
        self._threads = [alive for alive in self._threads if alive.is_alive()]
        self._threads.append(thread)
        thread.start()

    def wait(self, timeout: float = 30.0) -> None:
        """Wait for the jobs that are running, up to a time limit (a planned stop of the API)."""
        for thread in list(self._threads):
            thread.join(timeout)
