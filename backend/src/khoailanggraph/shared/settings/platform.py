"""The settings of the platform that every module runs on: the process, HTTP, the database, logs,
traces, files, the search of the web and the worker."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from khoailanggraph.shared.settings.app import AppSettings
from khoailanggraph.shared.settings.database import DatabaseSettings
from khoailanggraph.shared.settings.http import HttpSettings
from khoailanggraph.shared.settings.logging import LoggingSettings
from khoailanggraph.shared.settings.rate_limits import RateLimitSettings
from khoailanggraph.shared.settings.research import ResearchSettings
from khoailanggraph.shared.settings.storage import StorageSettings
from khoailanggraph.shared.settings.tracing import TracingSettings
from khoailanggraph.shared.settings.worker import WorkerSettings


class PlatformSettings(BaseModel):
    """A class of settings per concern of the platform, each read from the environment when it is
    not given. The settings of the modules extend it in the composition root; a caller that needs
    one concern takes that class, not the whole object."""

    model_config = ConfigDict(frozen=True)

    app: AppSettings = Field(default_factory=AppSettings)
    http: HttpSettings = Field(default_factory=HttpSettings)
    rate_limits: RateLimitSettings = Field(default_factory=RateLimitSettings)
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    tracing: TracingSettings = Field(default_factory=TracingSettings)
    research: ResearchSettings = Field(default_factory=ResearchSettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)
    worker: WorkerSettings = Field(default_factory=WorkerSettings)
