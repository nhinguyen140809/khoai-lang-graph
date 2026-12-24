"""Reading an HTTP URL with a time limit for each attempt, an optional deadline for all of them,
and a retry of a failure that may pass: a timeout, a lost connection, or an answer that asks to
try again later (408, 425, 429 and the 5xx answers of an overloaded or restarting server).

The wait before a retry grows exponentially up to a cap and is drawn at random below it (full
jitter), so that callers that failed together do not retry together; a `Retry-After` answer
waits at least as long as it asks, and one that asks for longer than `max_retry_after` is
not tried again. No retry starts when its wait would pass the deadline.
"""

from __future__ import annotations

import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from http import HTTPStatus
from typing import TYPE_CHECKING

from tenacity import Retrying, retry_if_exception, stop_after_attempt, wait_random_exponential

from khoailanggraph.shared.types.media_types import MediaType

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from datetime import timedelta

    from tenacity import RetryCallState

# The answers that ask the client to try again later.
TRANSIENT_STATUSES = frozenset(
    {
        HTTPStatus.REQUEST_TIMEOUT,
        HTTPStatus.TOO_EARLY,
        HTTPStatus.TOO_MANY_REQUESTS,
        HTTPStatus.INTERNAL_SERVER_ERROR,
        HTTPStatus.BAD_GATEWAY,
        HTTPStatus.SERVICE_UNAVAILABLE,
        HTTPStatus.GATEWAY_TIMEOUT,
    }
)
_PACKED = "gzip"
_SCHEMES = ("http://", "https://")


def is_transient(error: BaseException) -> bool:
    """Whether a failure may pass when the same request is sent again."""
    if isinstance(error, urllib.error.HTTPError):
        return error.code in TRANSIENT_STATUSES
    return isinstance(error, (urllib.error.URLError, TimeoutError, ConnectionError))


def retry_after_seconds(error: BaseException | None) -> float | None:
    """The wait that an answer asks for in its `Retry-After` header, in seconds."""
    if not isinstance(error, urllib.error.HTTPError) or error.headers is None:
        return None
    value = error.headers.get("Retry-After")
    try:
        return max(float(value), 0.0) if value is not None else None
    except ValueError:
        return None


@dataclass(frozen=True)
class HttpReader:
    """How one kind of request is read: its time limit, its attempts, the first and the longest wait
    between them, and the longest wait that an answer may ask for."""

    timeout: timedelta
    max_attempts: int
    retry_delay: timedelta
    max_retry_delay: timedelta
    max_retry_after: timedelta
    # What a request gets even when it starts closer to its deadline.
    min_timeout: timedelta
    sleep: Callable[[float], None] = time.sleep

    def get(
        self,
        url: str,
        params: Mapping[str, str | int] | None = None,
        *,
        user_agent: str,
        deadline: float | None = None,
        limit: int | None = None,
    ) -> bytes:
        """The body of the answer to a GET of `url` with `params` as its query string."""
        address = f"{url}?{urllib.parse.urlencode(params)}" if params else url
        request = urllib.request.Request(address, headers={"User-Agent": user_agent})  # noqa: S310 - read checks the scheme
        return self.read(request, deadline=deadline, limit=limit)

    def post_json(
        self, url: str, body: Mapping[str, object], *, deadline: float | None = None
    ) -> bytes:
        """The body of the answer to a POST of `body` as JSON."""
        request = urllib.request.Request(  # noqa: S310 - read checks the scheme
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": MediaType.JSON},
            method="POST",
        )
        return self.read(request, deadline=deadline)

    def read(
        self,
        request: urllib.request.Request,
        *,
        deadline: float | None = None,
        limit: int | None = None,
    ) -> bytes:
        """The body of the answer, at most `limit` bytes. `deadline` is a time.monotonic() value
        that no attempt outlasts. The last failure is raised when no attempt succeeds."""
        if not request.full_url.startswith(_SCHEMES):
            msg = f"only http and https URLs are read, not {request.full_url!r}"
            raise ValueError(msg)
        jitter = wait_random_exponential(
            multiplier=self.retry_delay.total_seconds(), max=self.max_retry_delay.total_seconds()
        )

        def wait(state: RetryCallState) -> float:
            asked = retry_after_seconds(state.outcome.exception() if state.outcome else None)
            drawn = jitter(state)
            return drawn if asked is None else max(drawn, asked)

        longest_wait = self.max_retry_after.total_seconds()
        attempts_spent = stop_after_attempt(self.max_attempts)

        def stop(state: RetryCallState) -> bool:
            if attempts_spent(state) or state.upcoming_sleep > longest_wait:
                return True
            return deadline is not None and time.monotonic() + state.upcoming_sleep >= deadline

        retrying = Retrying(
            stop=stop,
            wait=wait,
            retry=retry_if_exception(is_transient),
            sleep=self.sleep,
            reraise=True,
        )
        return retrying(self._read_once, request, deadline, limit)

    def _read_once(
        self, request: urllib.request.Request, deadline: float | None, limit: int | None
    ) -> bytes:
        timeout = self.timeout.total_seconds()
        if deadline is not None:
            left = max(deadline - time.monotonic(), self.min_timeout.total_seconds())
            timeout = min(timeout, left)
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - read checks the scheme
            body: bytes = response.read() if limit is None else response.read(limit)
            # Some sources compress their answer although the request does not offer to read it.
            packed = limit is None and response.headers.get("Content-Encoding") == _PACKED
        return gzip.decompress(body) if packed else body
