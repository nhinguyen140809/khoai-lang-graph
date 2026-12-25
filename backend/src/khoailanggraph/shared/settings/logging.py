"""The level and the format of the log lines."""

from __future__ import annotations

from khoailanggraph.shared.observability.logging import LogFormat, LogLevel
from khoailanggraph.shared.settings.env import EnvSettings


class LoggingSettings(EnvSettings):
    """The level and the format of the log lines."""

    log_level: LogLevel = LogLevel.INFO
    log_format: LogFormat = LogFormat.CONSOLE
