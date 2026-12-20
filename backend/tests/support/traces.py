"""Spans kept in memory, for a test that reads the trace of what it ran."""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING

from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from khoailanggraph.shared.observability.tracing import PayloadMode, start_tracing

if TYPE_CHECKING:
    from collections.abc import Iterator

    from opentelemetry.sdk.trace import ReadableSpan


@contextmanager
def kept_spans(payloads: PayloadMode = PayloadMode.FULL) -> Iterator[InMemorySpanExporter]:
    """Trace what runs in the block."""
    exporter = InMemorySpanExporter()
    stop = start_tracing("test", [SimpleSpanProcessor(exporter)], payloads)
    try:
        yield exporter
    finally:
        stop()


def attributes_of(span: ReadableSpan) -> dict[str, object]:
    return dict(span.attributes or {})


def named(exporter: InMemorySpanExporter, start: str) -> list[ReadableSpan]:
    """The finished spans whose name starts with these words, in the order they ended."""
    return [span for span in exporter.get_finished_spans() if span.name.startswith(start)]


def parent_of(exporter: InMemorySpanExporter, child: ReadableSpan) -> ReadableSpan | None:
    if child.parent is None:
        return None
    ids = {span.context.span_id: span for span in exporter.get_finished_spans()}
    return ids[child.parent.span_id]
