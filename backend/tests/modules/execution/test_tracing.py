"""The shared tracing: where spans nest, what they carry, and that off means nothing."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

import langsmith.utils
import pytest
import structlog
from opentelemetry.sdk.trace import SpanProcessor

from khoailanggraph.modules.execution.infrastructure.run_context.time_limit import call_within
from khoailanggraph.modules.model_access.adapters import turn_off_langsmith
from khoailanggraph.shared.observability import tracing
from khoailanggraph.shared.observability.logging import link_to_trace
from khoailanggraph.shared.observability.tracing import (
    OpenSpan,
    PayloadMode,
    TracingOptions,
    configure_tracing,
    in_current_context,
    open_span,
    span,
    start_tracing,
)
from support.settings import make_settings
from support.traces import attributes_of, kept_spans, named, parent_of


def _child() -> None:
    open_span("child", {}, span_type=OpenSpan).end()


def test_nothing_is_recorded_without_an_endpoint() -> None:
    configure_tracing("test", TracingOptions())()
    with span("work", {}, span_type=OpenSpan):
        assert tracing.current_span() is None
        assert tracing.current_trace_id() is None


def test_a_span_opened_in_another_thread_stays_in_the_trace() -> None:
    with kept_spans() as spans:
        with span("work", {}, span_type=OpenSpan), ThreadPoolExecutor(1) as pool:
            pool.submit(in_current_context(_child)).result()
            call_within(5, _child)
        parents = [parent_of(spans, child) for child in named(spans, "child")]
    assert [parent and parent.name for parent in parents] == ["work", "work"]


def test_a_new_trace_leaves_the_open_one_and_comes_back_to_it() -> None:
    with kept_spans() as spans:
        with span("request", {}, span_type=OpenSpan):
            with span("walk", {}, new_trace=True, span_type=OpenSpan):
                _child()
            _child()
        inside, after = named(spans, "child")
        assert [getattr(parent_of(spans, s), "name", None) for s in (inside, after)] == [
            "walk",
            "request",
        ]
        assert named(spans, "walk")[0].parent is None


def test_an_exception_marks_the_span_and_goes_on() -> None:
    with kept_spans() as spans:
        with pytest.raises(ValueError, match="no"), span("work", {}, span_type=OpenSpan):
            raise ValueError("no")  # noqa: EM101 - the message is the test
        failed = named(spans, "work")[0]
    assert not failed.status.is_ok
    assert failed.events[0].attributes == {
        "exception.type": "ValueError",
        "exception.message": "no",
    }


def test_a_viewer_that_does_not_respond_holds_the_stop_only_so_long(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Silent(SpanProcessor):
        def shutdown(self) -> None:
            Event().wait(5)

    monkeypatch.setattr(tracing, "STOP_TIMEOUT", timedelta(milliseconds=20))
    started = time.monotonic()
    start_tracing("test", [Silent()], PayloadMode.FULL)()
    assert time.monotonic() - started < 2


def test_a_long_text_loses_its_middle_and_the_json_stays_valid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(tracing.TEXT_LIMITS, PayloadMode.TRUNCATED, 4)
    with kept_spans(PayloadMode.TRUNCATED):
        kept = json.loads(tracing.payload_text([{"text": "abcdefgh", "n": 1}]) or "")
    assert kept[0]["n"] == 1
    assert kept[0]["text"].startswith("ab\n")
    assert kept[0]["text"].endswith("\ngh")
    assert "4 characters" in kept[0]["text"]


def test_without_payloads_a_span_has_no_content() -> None:
    with kept_spans(PayloadMode.OFF) as spans:
        with span("work", {"kept": 1}, span_type=OpenSpan) as opened:
            opened.set_payload("secret", "words of the user")
            opened.fail("words of the user")
        assert "words of the user" not in named(spans, "work")[0].to_json()
        assert attributes_of(named(spans, "work")[0]) == {"kept": 1}


def test_a_log_line_is_an_event_of_the_open_span_and_carries_its_trace() -> None:
    with kept_spans() as spans:
        with (
            span("work", {}, span_type=OpenSpan),
            structlog.testing.capture_logs(processors=[link_to_trace]) as lines,
        ):
            logger = structlog.get_logger()
            logger.warning("llm retry", attempt=1)
            logger.debug("detail")
        done = named(spans, "work")[0]
    assert [event.name for event in done.events] == ["llm retry"]
    assert dict(done.events[0].attributes or {})["attempt"] == "1"
    assert lines[0]["trace_id"] == format(done.context.trace_id, "032x")


def test_the_settings_read_the_variables_of_opentelemetry() -> None:
    options = make_settings(
        otel_exporter_otlp_endpoint="http://localhost:5001",
        otel_exporter_otlp_headers="x-mlflow-experiment-id=0, team = a=b",
    ).tracing.options()
    assert options.headers == {"x-mlflow-experiment-id": "0", "team": "a=b"}
    assert make_settings(otel_exporter_otlp_endpoint="").tracing.options().endpoint is None


def test_langsmith_stays_off_whatever_the_environment_says(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_TRACING_V2", "true")
    turn_off_langsmith()
    assert not langsmith.utils.tracing_is_enabled()
