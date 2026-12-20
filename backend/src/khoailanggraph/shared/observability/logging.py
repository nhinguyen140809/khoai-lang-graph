"""The configuration of the log: readable lines in a terminal, one JSON object per line for a
collector. A line logged while a span is open is an event of that span too."""

from __future__ import annotations

import logging
import sys
from enum import StrEnum
from typing import TYPE_CHECKING

import structlog

from khoailanggraph.shared.observability.tracing import current_span, current_trace_id

if TYPE_CHECKING:
    from structlog.typing import EventDict, WrappedLogger


class LogLevel(StrEnum):
    """The lowest level of the lines written."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"

    @classmethod
    def _missing_(cls, value: object) -> LogLevel | None:
        return cls.__members__.get(str(value).strip().upper())


class LogFormat(StrEnum):
    """How a line is written: readable in a terminal, or one JSON object for a collector."""

    CONSOLE = "console"
    JSON = "json"


DEBUG_METHOD = "debug"


def link_to_trace(_logger: WrappedLogger, method: str, line: EventDict) -> EventDict:
    """Add the line to the open span as an event, and the id of the trace to the line. A debug line
    stays out of the trace."""
    opened = current_span()
    if opened is None or method == DEBUG_METHOD:
        return line
    fields = {key: str(value) for key, value in line.items()}
    opened.add_event(fields.pop("event", method), {"log.level": method}, fields)
    return {**line, "trace_id": current_trace_id()}


def configure_logging(log_level: LogLevel, log_format: LogFormat) -> None:
    """Configure structlog and the stdlib root logger.

    Idempotent: repeated calls (tests creating many apps) re-configure cleanly.
    In production (`log_format = json`) every line becomes one JSON object a
    log collector can parse; in development the lines stay human-readable.
    """
    level = logging.getLevelNamesMapping()[log_level]
    logging.basicConfig(level=level, stream=sys.stdout, format="%(message)s", force=True)

    shared_processors: list[structlog.typing.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]
    renderer: structlog.typing.Processor
    if log_format == LogFormat.JSON:
        renderer = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=sys.stdout.isatty())

    structlog.configure(
        processors=[
            link_to_trace,
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
    )
    root = logging.getLogger()
    for handler in root.handlers:
        handler.setFormatter(formatter)
