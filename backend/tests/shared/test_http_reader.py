"""Reading a URL: a failure that may pass is tried again, within the attempts and the deadline."""

from __future__ import annotations

import gzip
import time
import urllib.error
import urllib.request
from datetime import timedelta
from email.message import Message
from typing import TYPE_CHECKING, Self

import pytest

from khoailanggraph.shared.search import http_reader as http

if TYPE_CHECKING:
    from collections.abc import Iterator

URL = "https://example.test/search"
GZIP_START = b"\x1f\x8b"


class _FakeAnswer:
    def __init__(self, body: bytes) -> None:
        self.body = body
        self.headers = Message()
        if body.startswith(GZIP_START):
            self.headers["Content-Encoding"] = "gzip"

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self, limit: int | None = None) -> bytes:
        return self.body if limit is None else self.body[:limit]


def _error(code: int, retry_after: str | None = None) -> urllib.error.HTTPError:
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError(URL, code, "error", headers, None)


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[object]]:
    """What each request is answered with, in order: an exception is raised, bytes are read."""
    queue: list[object] = []

    def urlopen(_request: urllib.request.Request, timeout: float) -> _FakeAnswer:
        assert timeout > 0
        answer = queue.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        assert isinstance(answer, bytes)
        return _FakeAnswer(answer)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    yield queue
    assert queue == [], "every planned answer was asked for"


def _reader(waits: list[float], max_attempts: int = 2) -> http.HttpReader:
    return http.HttpReader(
        timeout=timedelta(seconds=5.0),
        max_attempts=max_attempts,
        retry_delay=timedelta(seconds=0.5),
        max_retry_delay=timedelta(seconds=4.0),
        max_retry_after=timedelta(seconds=30.0),
        min_timeout=timedelta(milliseconds=100),
        sleep=waits.append,
    )


def test_a_failure_that_may_pass_is_tried_again(answers: list[object]) -> None:
    answers.extend([_error(503), b"ok"])
    waits: list[float] = []

    assert _reader(waits).read(urllib.request.Request(URL)) == b"ok"
    assert len(waits) == 1


@pytest.mark.parametrize("failure", [TimeoutError("slow"), urllib.error.URLError("reset")])
def test_a_timeout_or_a_lost_connection_is_tried_again(
    answers: list[object], failure: BaseException
) -> None:
    answers.extend([failure, b"ok"])

    assert _reader([]).read(urllib.request.Request(URL)) == b"ok"


def test_a_compressed_response_is_unpacked(answers: list[object]) -> None:
    answers.append(gzip.compress(b"ok"))

    assert _reader([]).read(urllib.request.Request(URL)) == b"ok"


def test_a_response_that_will_not_change_is_not_tried_again(answers: list[object]) -> None:
    answers.append(_error(404))
    waits: list[float] = []

    with pytest.raises(urllib.error.HTTPError):
        _reader(waits).read(urllib.request.Request(URL))
    assert waits == []


def test_the_last_failure_is_raised_when_every_attempt_fails(answers: list[object]) -> None:
    answers.extend([_error(503), _error(502), _error(500)])

    with pytest.raises(urllib.error.HTTPError) as raised:
        _reader([], max_attempts=3).read(urllib.request.Request(URL))
    assert raised.value.code == 500


def test_the_wait_is_at_least_what_retry_after_asks(answers: list[object]) -> None:
    answers.extend([_error(429, retry_after="2"), b"ok"])
    waits: list[float] = []

    _reader(waits).read(urllib.request.Request(URL))
    assert waits[0] >= 2.0


@pytest.mark.parametrize("asked", ["3600", "inf"])
def test_a_response_that_asks_for_a_long_wait_is_not_tried_again(
    answers: list[object], asked: str
) -> None:
    answers.append(_error(429, retry_after=asked))
    waits: list[float] = []

    with pytest.raises(urllib.error.HTTPError):
        _reader(waits).read(urllib.request.Request(URL))
    assert waits == []


def test_no_retry_starts_when_its_wait_passes_the_deadline(answers: list[object]) -> None:
    answers.append(_error(429, retry_after="30"))
    waits: list[float] = []

    with pytest.raises(urllib.error.HTTPError):
        _reader(waits).read(urllib.request.Request(URL), deadline=time.monotonic() + 1.0)
    assert waits == []


def test_a_url_that_is_not_http_is_refused() -> None:
    with pytest.raises(ValueError, match="only http and https"):
        _reader([]).read(urllib.request.Request("file:///etc/passwd"))  # noqa: S310 - the refused scheme
