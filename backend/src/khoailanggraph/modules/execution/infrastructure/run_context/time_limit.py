"""A call that the caller waits for only so long."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

from khoailanggraph.shared.observability.tracing import in_current_context

if TYPE_CHECKING:
    from collections.abc import Callable


def call_within[**P, R](
    seconds: float, call: Callable[P, R], *args: P.args, **kwargs: P.kwargs
) -> R:
    """The result of the call, which runs in a thread of its own. Raises `TimeoutError` after the
    given time; the call then ends on its own and its result is lost."""
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        return pool.submit(in_current_context(call), *args, **kwargs).result(timeout=seconds)
    finally:
        pool.shutdown(wait=False)
