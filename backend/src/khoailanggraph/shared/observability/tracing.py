"""Traces: spans of OpenTelemetry, sent to a viewer when an endpoint is configured.

Code opens spans and never learns where they go. Until `configure_tracing` or `start_tracing` is
called, opening a span does nothing. No other package imports OpenTelemetry.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from contextvars import copy_context
from dataclasses import dataclass, field
from datetime import timedelta
from enum import StrEnum
from threading import Thread
from typing import TYPE_CHECKING

from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from contextvars import Token

    from opentelemetry.context import Context
    from opentelemetry.sdk.trace import SpanProcessor

type Attributes = Mapping[str, str | int | float | bool | None]

INSTRUMENTATION_NAME = "khoailanggraph"
TRACES_PATH = "/v1/traces"
# Spans carry whole prompts, so a request to the viewer holds fewer of them than the default 512.
SPANS_PER_REQUEST = 32
# How long a process that stops waits for its last spans to be sent; a viewer that does not answer
# would otherwise hold it for the 30 seconds of the SDK.
STOP_TIMEOUT = timedelta(seconds=5)


class PayloadMode(StrEnum):
    """How much of the content (messages, arguments, results) a span carries."""

    FULL = "full"
    TRUNCATED = "truncated"
    OFF = "off"


# The longest text of a payload, in characters; a longer one loses its middle.
TEXT_LIMITS = {PayloadMode.FULL: 200_000, PayloadMode.TRUNCATED: 4_000}


@dataclass(frozen=True)
class TracingOptions:
    """Where the spans go; without an endpoint nothing is traced."""

    endpoint: str | None = None
    headers: Mapping[str, str] = field(default_factory=dict)
    payloads: PayloadMode = PayloadMode.FULL


@dataclass(frozen=True)
class _Tracing:
    """The tracing of the process."""

    tracer: trace.Tracer
    payloads: PayloadMode


_OFF = _Tracing(trace.NoOpTracer(), PayloadMode.OFF)
_active = _OFF


def configure_tracing(service_name: str, options: TracingOptions) -> Callable[[], None]:
    """Send the spans of the process to the endpoint of the options, if there is one. Returns what
    the process calls before it stops, so that the last spans are sent."""
    if options.endpoint is None:
        return lambda: None
    return start_tracing(
        service_name, [otlp_processor(options.endpoint, options.headers)], options.payloads
    )


def otlp_processor(endpoint: str, headers: Mapping[str, str]) -> SpanProcessor:
    """What sends the spans in batches to the viewer at the base address `endpoint`."""
    exporter = OTLPSpanExporter(endpoint=endpoint.rstrip("/") + TRACES_PATH, headers=dict(headers))
    return BatchSpanProcessor(exporter, max_export_batch_size=SPANS_PER_REQUEST)


def start_tracing(
    service_name: str, processors: Sequence[SpanProcessor], payloads: PayloadMode
) -> Callable[[], None]:
    """Hand every span to each of the processors. Returns the function that stops it."""
    global _active  # noqa: PLW0603 - one tracing for the whole process
    provider = TracerProvider(
        resource=Resource.create({SERVICE_NAME: service_name}), shutdown_on_exit=False
    )
    for processor in processors:
        provider.add_span_processor(processor)
    _active = _Tracing(provider.get_tracer(INSTRUMENTATION_NAME), payloads)

    def stop() -> None:
        global _active  # noqa: PLW0603 - one tracing for the whole process
        _active = _OFF
        last_spans = Thread(target=provider.shutdown, daemon=True)
        last_spans.start()
        last_spans.join(STOP_TIMEOUT.total_seconds())

    return stop


class OpenSpan:
    """A span that has started; the one who opened it ends it."""

    def __init__(self, span: trace.Span, token: Token[Context] | None) -> None:
        self._span = span
        self._token = token

    def set(self, attributes: Attributes) -> None:
        """Add attributes; one whose value is None is left out."""
        self._span.set_attributes(_present(attributes))

    def set_payload(self, name: str, value: object) -> None:
        """Add content, as JSON unless it is a text, cut to what the payload mode allows."""
        if self._span.is_recording() and (text := payload_text(value)) is not None:
            self._span.set_attribute(name, text)

    def add_event(self, name: str, attributes: Attributes, payload: Attributes) -> None:
        """Add something that happened at this moment; `payload` is content, so it may be cut."""
        if not self._span.is_recording():
            return
        texts = {key: payload_text(value) for key, value in _present(payload).items()}
        self._span.add_event(name, _present({**attributes, **texts}))

    def fail(self, error: BaseException | str) -> None:
        """Mark the work of the span as failed."""
        kind = type(error).__name__ if isinstance(error, BaseException) else "error"
        self._span.set_status(trace.StatusCode.ERROR, kind)
        self.add_event("exception", {"exception.type": kind}, {"exception.message": str(error)})

    def end(self) -> None:
        """End the span; the spans opened from now on are not its children."""
        if self._token is not None:
            otel_context.detach(self._token)
            self._token = None
        self._span.end()


def open_span[SpanT: OpenSpan](
    name: str,
    attributes: Attributes,
    *,
    new_trace: bool = False,
    is_parent: bool = True,
    span_type: type[SpanT],
) -> SpanT:
    """Start a span under the current one, or as the root of a new trace.

    Unless `is_parent` is false, the spans opened until it ends are its children; it must then be
    ended in the thread that opened it.
    """
    parent = otel_context.Context() if new_trace else None
    started = _active.tracer.start_span(name, context=parent, attributes=_present(attributes))
    token = None
    if is_parent and started.is_recording():
        token = otel_context.attach(trace.set_span_in_context(started, parent))
    return span_type(started, token)


@contextmanager
def span[SpanT: OpenSpan](
    name: str, attributes: Attributes, *, new_trace: bool = False, span_type: type[SpanT]
) -> Iterator[SpanT]:
    """A span around a block; an exception that leaves the block marks it as failed."""
    opened = open_span(name, attributes, new_trace=new_trace, span_type=span_type)
    try:
        yield opened
    except BaseException as error:
        opened.fail(error)
        raise
    finally:
        opened.end()


def current_span() -> OpenSpan | None:
    """The span that is open here, if any, for a fact about it."""
    current = trace.get_current_span()
    return OpenSpan(current, None) if current.is_recording() else None


def current_trace_id() -> str | None:
    """The id of the trace that is open here, as a viewer shows it."""
    current = trace.get_current_span()
    if not current.is_recording():
        return None
    return trace.format_trace_id(current.get_span_context().trace_id)


def in_current_context[**P, R](call: Callable[P, R]) -> Callable[P, R]:
    """The call, with the context of here wherever it runs: a thread pool does not pass it on."""
    context = copy_context()

    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        return context.run(call, *args, **kwargs)

    return run


def payload_text(value: object) -> str | None:
    """The content as a span carries it; None when spans carry no content."""
    limit = TEXT_LIMITS.get(_active.payloads)
    if limit is None:
        return None
    cut = _cut(value, limit)
    return cut if isinstance(cut, str) else json.dumps(cut, ensure_ascii=False, default=str)


def _cut(value: object, limit: int) -> object:
    """The value with each long text shortened, so that its JSON stays valid."""
    if isinstance(value, str):
        left_out = len(value) - limit
        if left_out <= 0:
            return value
        half = limit // 2
        return f"{value[:half]}\n[... {left_out} characters left out ...]\n{value[-half:]}"
    if isinstance(value, Mapping):
        return {str(key): _cut(part, limit) for key, part in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, bytes):
        return [_cut(part, limit) for part in value]
    return value


def _present(attributes: Attributes) -> dict[str, str | int | float | bool]:
    return {key: value for key, value in attributes.items() if value is not None}
