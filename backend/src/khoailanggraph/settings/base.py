"""The settings of the process: one object holding a class of settings per concern."""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field

from khoailanggraph.settings.agents import AgentSettings
from khoailanggraph.settings.app import AppSettings
from khoailanggraph.settings.assistant import AssistantSettings
from khoailanggraph.settings.auth import AuthSettings
from khoailanggraph.settings.config_file import check_file, paths_of
from khoailanggraph.settings.database import DatabaseSettings
from khoailanggraph.settings.decisions import DecisionSettings
from khoailanggraph.settings.env import APP_CONFIG_FILE, EnvSettings
from khoailanggraph.settings.http import HttpSettings
from khoailanggraph.settings.llm import LlmSettings
from khoailanggraph.settings.logging import LoggingSettings
from khoailanggraph.settings.rate_limits import RateLimitSettings
from khoailanggraph.settings.research import ResearchSettings
from khoailanggraph.settings.runs import RunSettings
from khoailanggraph.settings.storage import StorageSettings
from khoailanggraph.settings.tracing import TracingSettings
from khoailanggraph.settings.worker import WorkerSettings

if TYPE_CHECKING:
    from pathlib import Path


class Settings(BaseModel):
    """Every class of settings, each read from the environment when it is not given.

    A caller that needs one concern takes that class, not the whole object.
    """

    model_config = ConfigDict(frozen=True)

    app: AppSettings = Field(default_factory=AppSettings)
    http: HttpSettings = Field(default_factory=HttpSettings)
    auth: AuthSettings = Field(default_factory=AuthSettings)
    rate_limits: RateLimitSettings = Field(default_factory=RateLimitSettings)
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    tracing: TracingSettings = Field(default_factory=TracingSettings)
    llm: LlmSettings = Field(default_factory=LlmSettings)
    research: ResearchSettings = Field(default_factory=ResearchSettings)
    decisions: DecisionSettings = Field(default_factory=DecisionSettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)
    runs: RunSettings = Field(default_factory=RunSettings)
    agents: AgentSettings = Field(default_factory=AgentSettings)
    assistant: AssistantSettings = Field(default_factory=AssistantSettings)
    worker: WorkerSettings = Field(default_factory=WorkerSettings)


def concerns() -> dict[str, type[EnvSettings]]:
    """The class of settings of each concern."""
    return {
        name: field.annotation
        for name, field in Settings.model_fields.items()
        if isinstance(field.annotation, type) and issubclass(field.annotation, EnvSettings)
    }


def check_config_file(file: Path = APP_CONFIG_FILE) -> None:
    """Refuse a config file whose keys are not exactly the ones that the settings read."""
    check_file(
        file, {path for concern in concerns().values() for path in paths_of(concern).values()}
    )


@lru_cache
def get_settings() -> Settings:
    """Process-wide settings; import-time free (call inside functions)."""
    check_config_file()
    return Settings()
