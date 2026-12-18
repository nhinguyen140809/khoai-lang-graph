"""structlog configuration: pretty console lines in development, JSON in production."""

from __future__ import annotations

import logging
import sys
from enum import StrEnum

import structlog

from khoailanggraph.settings.env import EnvSettings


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


class LoggingSettings(EnvSettings):
    """The level and the format of the log lines."""

    log_level: LogLevel = LogLevel.INFO
    log_format: LogFormat = LogFormat.CONSOLE


def configure_logging(settings: LoggingSettings) -> None:
    """Configure structlog and the stdlib root logger from `settings`.

    Idempotent: repeated calls (tests creating many apps) re-configure cleanly.
    In production (`log_format = json`) every line becomes one JSON object a
    log collector can parse; in development the lines stay human-readable.
    """
    level = logging.getLevelNamesMapping()[settings.log_level]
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
    if settings.log_format == LogFormat.JSON:
        renderer = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=sys.stdout.isatty())

    structlog.configure(
        processors=[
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
