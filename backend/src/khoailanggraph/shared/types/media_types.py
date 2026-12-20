"""The media types that the application sends or answers with."""

from __future__ import annotations

from enum import StrEnum


class MediaType(StrEnum):
    """What the body of a request or an answer is written in, as `Content-Type` names it."""

    CSV = "text/csv"
    EVENT_STREAM = "text/event-stream"
    JSON = "application/json"
    MARKDOWN = "text/markdown"
    PROBLEM_JSON = "application/problem+json"
