"""What every class of settings shares: where the backend lives and how the environment is read."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from khoailanggraph.shared.settings.config_file import ConfigFileSource

# src/khoailanggraph/shared/settings/env.py -> parents[4] is the backend/ directory.
BACKEND_DIR = Path(__file__).resolve().parents[4]
# How the application behaves, as against the keys and addresses of the environment.
APP_CONFIG_FILE = BACKEND_DIR / "config" / "app.yaml"


def env_value(name: str) -> str | None:
    """The value of a variable that a file names (for example the `api_key_env` of a model).

    The process environment wins, then `backend/.env`; a variable that is not set, or is empty,
    gives None. Such a variable has no field in the settings, so it is read by name.
    """
    value = os.environ.get(name) or dotenv_values(BACKEND_DIR / ".env").get(name)
    return value or None


class EnvSettings(BaseSettings):
    """The base of each class of settings: one concern, read from the environment.

    Values come from environment variables or a `.env` file next to the backend (never
    committed). The name of a variable is the name of its field, so splitting the settings by
    concern changes no variable. A field marked `InFile` takes its value from `config/app.yaml`
    unless a variable overrides it; every other field pins a development default.
    """

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """The sources in the order they win: the config file comes last."""
        config_file = ConfigFileSource(settings_cls, APP_CONFIG_FILE)
        return init_settings, env_settings, dotenv_settings, file_secret_settings, config_file
