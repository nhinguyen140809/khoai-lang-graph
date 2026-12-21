"""Reads the spans of a run: the calls to the models and of the tools, by the names that the tracing
of the product gives them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

type Span = Mapping[str, Any]

OPERATION = "gen_ai.operation.name"
COST = "khoai.cost_usd"
INPUT_TOKENS = "gen_ai.usage.input_tokens"
OUTPUT_TOKENS = "gen_ai.usage.output_tokens"
CACHE_READ_TOKENS = "gen_ai.usage.cache_read.input_tokens"
ERROR = "ERROR"
ANSWER_PROBLEM = "khoai.answer.problem"


def _of_operation(spans: Iterable[Span], operation: str) -> list[Span]:
    return [span for span in spans if span["attributes"].get(OPERATION) == operation]


def model_calls(spans: Iterable[Span]) -> list[Span]:
    """The calls to a model."""
    return _of_operation(spans, "chat")


def tool_calls(spans: Iterable[Span]) -> list[Span]:
    """The calls of a tool."""
    return _of_operation(spans, "execute_tool")


def total(spans: Iterable[Span], attribute: str) -> float:
    """The sum of a number over the spans; a span without it counts as zero."""
    return sum(span["attributes"].get(attribute) or 0 for span in spans)


def cost_of(spans: Iterable[Span]) -> float:
    """What the calls to the models cost, in US dollars."""
    return round(total(model_calls(spans), COST), 6)


def failed(spans: Sequence[Span]) -> list[Span]:
    """The calls that ended with an error."""
    return [span for span in spans if span["status"]["status_code"] == ERROR]


def count_events(spans: Iterable[Span], name: str) -> int:
    """How many events of this name the spans hold."""
    return sum(event["name"] == name for span in spans for event in span["events"])
