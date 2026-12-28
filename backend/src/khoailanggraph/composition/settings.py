"""The settings of the process: the settings of the platform and of each module, one class per
concern, and the check of the config file against them."""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from pydantic import Field

from khoailanggraph.modules.accounts.adapters import AuthSettings
from khoailanggraph.modules.assistant.adapters import AssistantSettings
from khoailanggraph.modules.execution.adapters import CheckpointSettings
from khoailanggraph.modules.model_access.adapters import LlmSettings
from khoailanggraph.modules.runs.adapters import RunSettings
from khoailanggraph.modules.usage.adapters import UsageSettings
from khoailanggraph.modules.workflow import AgentSettings, DecisionSettings
from khoailanggraph.shared.settings import EnvSettings, PlatformSettings
from khoailanggraph.shared.settings.config_file import check_file, paths_of
from khoailanggraph.shared.settings.env import APP_CONFIG_FILE

if TYPE_CHECKING:
    from pathlib import Path


class Settings(PlatformSettings):
    """The settings of the platform with those of every module, each read from the environment
    when it is not given. A caller that needs one concern takes that class, not the whole object.
    """

    auth: AuthSettings = Field(default_factory=AuthSettings)
    llm: LlmSettings = Field(default_factory=LlmSettings)
    decisions: DecisionSettings = Field(default_factory=DecisionSettings)
    runs: RunSettings = Field(default_factory=RunSettings)
    checkpoints: CheckpointSettings = Field(default_factory=CheckpointSettings)
    usage: UsageSettings = Field(default_factory=UsageSettings)
    agents: AgentSettings = Field(default_factory=AgentSettings)
    assistant: AssistantSettings = Field(default_factory=AssistantSettings)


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
